import csv
import re
import statistics
from collections import defaultdict
from pathlib import Path

from relatorio_detalhado import create_detailed_report

ROOT = Path(__file__).resolve().parent
RAW_CSV = ROOT / "medicoes.csv"
SUMMARY_CSV = ROOT / "resumo_configuracoes.csv"
CHART_DIR = ROOT / "graficos"
REPORT = ROOT / "relatorio.pdf"

CONFIG_ORDER = ("1x2", "1x4", "1x6", "1x8", "2x8", "4x8",
                "2x4", "4x2", "1x16", "1x32")
SCALABILITY = ("1x2", "1x4", "1x6", "1x8", "2x8", "4x8")
NETWORK = ("1x8", "2x4", "4x2")
PROCESSES_PER_NODE = ("1x8", "1x16", "1x32")

NUMBER = r"([0-9]+(?:\.[0-9]+)?)"
PATTERNS = {
    "tempo_total_s": re.compile(r"^Tempo total:\s+" + NUMBER + r"\s+s\s*$", re.M),
    "tempo_geracao_s": re.compile(r"^Tempo de geração:\s+" + NUMBER + r"\s+s\s*$", re.M),
    "tempo_distribuicao_s": re.compile(
        r"^Tempo de distribuição \(máximo\):\s+" + NUMBER + r"\s+s\s*$", re.M),
    "tempo_calculo_s": re.compile(
        r"^Tempo de cálculo \(máximo\):\s+" + NUMBER + r"\s+s\s*$", re.M),
    "tempo_calculo_sequencial_s": re.compile(
        r"^Tempo de multiplicação:\s+" + NUMBER + r"\s+s\s*$", re.M),
    "tempo_coleta_s": re.compile(r"^Tempo de coleta:\s+" + NUMBER + r"\s+s\s*$", re.M),
}
REPETITION = re.compile(r"^== Repetição\s+(\d+)\s*$", re.M)
RANK_TIME = re.compile(
    r"^Tempo de cálculo rank\s+(\d+):\s+" + NUMBER + r"\s+s\s*$", re.M)
DIMENSION = re.compile(r"^(?:Sequencial|Paralelo): N=(\d+)\b", re.M)
PARALLEL_FILE = re.compile(r"^paralelo-(\d+)x(\d+)\.(\d+)\.out$")
SEQUENTIAL_FILE = re.compile(r"^sequencial\.(\d+)\.out$")

RAW_FIELDS = (
    "configuracao", "nodes", "processes", "repetition", "job_id",
    "tempo_total_s", "tempo_geracao_s", "tempo_distribuicao_s",
    "tempo_calculo_s", "tempo_coleta_s", "calculo_por_rank_s",
    "validacao", "arquivo_saida",
)


def match_value(pattern, text, label, path, repetition):
    match = pattern.search(text)
    if not match:
        raise ValueError(
            f"{path}: repetição {repetition} não contém o campo '{label}'")
    return float(match.group(1))


def parse_output(path):
    sequential_match = SEQUENTIAL_FILE.match(path.name)
    parallel_match = PARALLEL_FILE.match(path.name)
    if sequential_match:
        config, nodes, processes = "sequencial", 1, 1
        job_id, sequential = int(sequential_match.group(1)), True
    elif parallel_match:
        nodes = int(parallel_match.group(1))
        processes_per_node = int(parallel_match.group(2))
        config = f"{nodes}x{processes_per_node}"
        processes = nodes * processes_per_node
        job_id, sequential = int(parallel_match.group(3)), False
    else:
        return []

    text = path.read_text(encoding="utf-8", errors="replace")
    markers = list(REPETITION.finditer(text))
    repetitions = [int(marker.group(1)) for marker in markers]
    if repetitions != list(range(1, 11)):
        raise ValueError(
            f"{path}: esperadas repetições 1–10; encontradas {repetitions}")

    rows = []
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        block = text[marker.end():end]
        repetition = int(marker.group(1))
        dimension = DIMENSION.search(block)
        if not dimension or int(dimension.group(1)) != 5000:
            found = dimension.group(1) if dimension else "ausente"
            raise ValueError(
                f"{path}: repetição {repetition} usa N={found}; esperado N=5000")
        total = match_value(PATTERNS["tempo_total_s"], block,
                            "Tempo total", path, repetition)
        generation = match_value(PATTERNS["tempo_geracao_s"], block,
                                 "Tempo de geração", path, repetition)
        if sequential:
            calculation = match_value(
                PATTERNS["tempo_calculo_sequencial_s"], block,
                "Tempo de multiplicação", path, repetition)
            distribution = collection = None
            rank_times = {}
            valid = True
        else:
            distribution = match_value(
                PATTERNS["tempo_distribuicao_s"], block,
                "Tempo de distribuição (máximo)", path, repetition)
            calculation = match_value(
                PATTERNS["tempo_calculo_s"], block,
                "Tempo de cálculo (máximo)", path, repetition)
            collection = match_value(
                PATTERNS["tempo_coleta_s"], block,
                "Tempo de coleta", path, repetition)
            rank_times = {
                int(rank): float(value)
                for rank, value in RANK_TIME.findall(block)
            }
            valid = set(rank_times) == set(range(processes))

        rank_text = ";".join(
            f"{rank}:{rank_times[rank]:.6f}" for rank in sorted(rank_times))
        rows.append({
            "configuracao": config,
            "nodes": nodes,
            "processes": processes,
            "repetition": repetition,
            "job_id": job_id,
            "tempo_total_s": total,
            "tempo_geracao_s": generation,
            "tempo_distribuicao_s": distribution,
            "tempo_calculo_s": calculation,
            "tempo_coleta_s": collection,
            "calculo_por_rank_s": rank_text,
            "validacao": "ok" if valid else "incompleta_rank",
            "arquivo_saida": str(path.relative_to(ROOT)),
            "_rank_times": rank_times,
        })
    return rows


def load_runs():
    paths = sorted((ROOT / "sequencial").glob("sequencial.*.out"))
    paths += sorted((ROOT / "paralelo").glob("paralelo-*.out"))
    rows = []
    for path in paths:
        rows.extend(parse_output(path))
    if not rows:
        raise ValueError("Nenhum arquivo de saída de medição foi encontrado.")
    return rows


def write_raw_csv(rows):
    with RAW_CSV.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=RAW_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in RAW_FIELDS})


def median_field(rows, field):
    values = [row[field] for row in rows if row.get(field) is not None]
    return statistics.median(values) if values else None


def build_summary(rows):
    valid = [row for row in rows if row["validacao"] == "ok"]
    sequential = [row for row in valid if row["configuracao"] == "sequencial"]
    if len(sequential) < 10:
        raise ValueError(
            f"São necessárias 10 execuções sequenciais válidas; encontradas {len(sequential)}")
    reference = statistics.median(row["tempo_total_s"] for row in sequential)

    by_config = defaultdict(list)
    for row in valid:
        if row["configuracao"] != "sequencial":
            by_config[row["configuracao"]].append(row)

    summary = {}
    missing = []
    for config in CONFIG_ORDER:
        samples = by_config[config]
        if len(samples) < 10:
            missing.append(f"{config}: {len(samples)}/10")
            continue
        totals = [row["tempo_total_s"] for row in samples]
        median = statistics.median(totals)
        nodes, ppn = map(int, config.split("x"))
        speedup = reference / median
        summary[config] = {
            "nodes": nodes,
            "processes_per_node": ppn,
            "processes": nodes * ppn,
            "runs": len(samples),
            "tempo_total_mediana_s": median,
            "tempo_total_minimo_s": min(totals),
            "tempo_total_maximo_s": max(totals),
            "speedup": speedup,
            "efficiency": speedup / (nodes * ppn),
            "tempo_geracao_s": median_field(samples, "tempo_geracao_s"),
            "tempo_distribuicao_s": median_field(samples, "tempo_distribuicao_s"),
            "tempo_calculo_s": median_field(samples, "tempo_calculo_s"),
            "tempo_coleta_s": median_field(samples, "tempo_coleta_s"),
            "cv_total_percent": (
                statistics.stdev(totals) / statistics.mean(totals) * 100
                if len(totals) > 1 and statistics.mean(totals) else 0.0
            ),
        }
    if missing:
        raise ValueError(
            "Faltam pelo menos 10 execuções válidas por configuração: "
            + ", ".join(missing))

    seq_generation = statistics.median(
        row["tempo_geracao_s"] for row in sequential)
    fraction = seq_generation / reference if reference else 0.0
    return summary, sequential, reference, seq_generation, fraction


def write_summary_csv(summary, sequential):
    fields = (
        "configuracao", "nodes", "processes_per_node", "processes", "runs",
        "tempo_total_mediana_s", "tempo_total_minimo_s",
        "tempo_total_maximo_s", "speedup", "efficiency",
        "tempo_geracao_s", "tempo_distribuicao_s", "tempo_calculo_s",
        "tempo_coleta_s", "cv_total_percent",
    )
    with SUMMARY_CSV.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerow({
            "configuracao": "sequencial", "nodes": 1,
            "processes_per_node": 1, "processes": 1, "runs": len(sequential),
            "tempo_total_mediana_s": statistics.median(
                row["tempo_total_s"] for row in sequential),
            "tempo_total_minimo_s": min(
                row["tempo_total_s"] for row in sequential),
            "tempo_total_maximo_s": max(
                row["tempo_total_s"] for row in sequential),
            "speedup": 1.0,
            "efficiency": 1.0,
        })
        for config in CONFIG_ORDER:
            writer.writerow({"configuracao": config, **summary[config]})


def phase_chart(summary, configs, title, output_path):
    import matplotlib.pyplot as plt
    import numpy as np

    phases = (
        ("tempo_geracao_s", "Geração"),
        ("tempo_distribuicao_s", "Distribuição"),
        ("tempo_calculo_s", "Cálculo"),
        ("tempo_coleta_s", "Coleta"),
    )
    positions = np.arange(len(configs))
    width = 0.18
    fig, axis = plt.subplots(figsize=(9, 5))
    for index, (field, label) in enumerate(phases):
        values = [summary[config][field] or 0 for config in configs]
        axis.bar(positions + (index - 1.5) * width, values, width, label=label)
    axis.set_xticks(positions)
    axis.set_xticklabels(configs)
    axis.set_ylabel("Tempo mediano (s)")
    axis.set_title(title)
    axis.legend()
    axis.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(output_path, dpi=160)
    return fig


def create_report(rows, summary, sequential, reference, generation, fraction):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.backends.backend_pdf import PdfPages

    CHART_DIR.mkdir(exist_ok=True)
    amdahl = 1 / fraction if fraction > 0 else float("inf")
    seq_times = [row["tempo_total_s"] for row in sequential]
    fastest = min(CONFIG_ORDER, key=lambda config: summary[config]["tempo_total_mediana_s"])
    most_efficient = max(CONFIG_ORDER, key=lambda config: summary[config]["efficiency"])
    fastest_row, efficient_row = summary[fastest], summary[most_efficient]

    scale_p = [summary[c]["processes"] for c in SCALABILITY]
    scale_s = [summary[c]["speedup"] for c in SCALABILITY]
    fig, axis = plt.subplots(figsize=(8, 5))
    axis.loglog(scale_p, scale_s, "o-", label="Speedup medido")
    ideal_p = np.array([1] + scale_p)
    axis.loglog(ideal_p, ideal_p, "--", label="Ideal: S(P)=P")
    if fraction > 0:
        axis.axhline(amdahl, linestyle=":", color="crimson",
                     label=f"Teto de Amdahl = {amdahl:.2f}")
    axis.set_xlabel("Processos")
    axis.set_ylabel("Speedup")
    axis.set_title("Escalabilidade: speedup")
    axis.grid(True, which="both", alpha=0.25)
    axis.legend()
    fig.tight_layout()
    speedup_path = CHART_DIR / "speedup_escalabilidade.png"
    fig.savefig(speedup_path, dpi=160)
    plt.close(fig)

    fig, axis = plt.subplots(figsize=(8, 5))
    axis.plot(scale_p, [summary[c]["efficiency"] for c in SCALABILITY], "o-")
    axis.set_xlabel("Processos")
    axis.set_ylabel("Eficiência")
    axis.set_title("Escalabilidade: eficiência")
    axis.set_ylim(bottom=0)
    axis.grid(True, alpha=0.25)
    fig.tight_layout()
    efficiency_path = CHART_DIR / "eficiencia_escalabilidade.png"
    fig.savefig(efficiency_path, dpi=160)
    plt.close(fig)

    network_fig = phase_chart(
        summary, NETWORK, "Fases: série de rede (8 processos)",
        CHART_DIR / "fases_rede.png")
    plt.close(network_fig)
    process_fig = phase_chart(
        summary, PROCESSES_PER_NODE, "Fases: processos por nó",
        CHART_DIR / "fases_processos_por_no.png")
    plt.close(process_fig)

    rank_values = defaultdict(list)
    incomplete_rows = [row for row in rows if row["validacao"] != "ok"]
    incomplete_jobs = sorted({row["job_id"] for row in incomplete_rows})
    for row in rows:
        if row["validacao"] != "ok" or row["configuracao"] == "sequencial":
            continue
        for rank, value in row["_rank_times"].items():
            rank_values[(row["configuracao"], rank)].append(value)
    rank_spreads = {}
    for config in CONFIG_ORDER:
        medians = [
            statistics.median(rank_values[(config, rank)])
            for rank in range(summary[config]["processes"])
            if rank_values[(config, rank)]
        ]
        if medians:
            rank_spreads[config] = max(medians) - min(medians)
    most_uneven = max(rank_spreads, key=rank_spreads.get) if rank_spreads else None

    anomalies = []
    for config in CONFIG_ORDER:
        item = summary[config]
        if item["speedup"] > item["processes"] * 1.05:
            anomalies.append(f"{config}: speedup acima de P")
        if fraction > 0 and item["speedup"] > amdahl * 1.05:
            anomalies.append(f"{config}: speedup acima do teto de Amdahl")
        if item["cv_total_percent"] > 10:
            anomalies.append(f"{config}: variação de tempo >10%")

    with PdfPages(REPORT) as pdf:
        fig = plt.figure(figsize=(8.27, 11.69))
        fig.suptitle("Processamento Paralelo com MPI — T2", fontsize=18, y=0.97)
        fig.text(
            0.08, 0.91,
            "Matrizes 5000×5000; Go + MPI; semente 42; medições feitas "
            "exclusivamente em jobs Slurm com nós exclusivos.\n"
            "Conta LAD: fppd34001. Hardware observado: Intel Xeon E5520, "
            "x86_64, 8 núcleos físicos e 16 threads por nó.",
            fontsize=9, va="top", wrap=True)
        fig.text(
            0.08, 0.83,
            "Divisão: blocos contíguos de linhas de A, distribuídos com "
            "repartição do resto. O rank 0 gera A e B e distribui B inteira "
            "e o bloco de A; cada rank calcula suas linhas de C e envia o "
            "bloco ao rank 0. O tempo total é medido no rank 0, do início "
            "da geração até a coleta completa; distribuição e cálculo são "
            "reportados pelo máximo entre ranks. A coleta é cronometrada "
            "no rank 0 durante o recebimento dos resultados e pode incluir "
            "espera por ranks que ainda estejam calculando.",
            fontsize=9, va="top", wrap=True)

        table_rows = []
        table_rows.append([
            "Sequencial", "1", "1", f"{reference:.3f}",
            f"{min(seq_times):.3f}", f"{max(seq_times):.3f}", "1.00", "1.00"])
        for config in CONFIG_ORDER:
            item = summary[config]
            table_rows.append([
                config, str(item["nodes"]), str(item["processes"]),
                f'{item["tempo_total_mediana_s"]:.3f}',
                f'{item["tempo_total_minimo_s"]:.3f}',
                f'{item["tempo_total_maximo_s"]:.3f}',
                f'{item["speedup"]:.2f}', f'{item["efficiency"]:.2f}',
            ])
        axis = fig.add_axes([0.04, 0.31, 0.92, 0.39])
        axis.axis("off")
        table = axis.table(
            cellText=table_rows,
            colLabels=("Config.", "Nós", "P", "Mediana (s)",
                       "Mín. (s)", "Máx. (s)", "Speedup", "Eficiência"),
            loc="center", cellLoc="center",
            colWidths=(0.16, 0.08, 0.06, 0.15, 0.13, 0.13, 0.12, 0.14),
        )
        table.auto_set_font_size(False)
        for cell in table.get_celld().values():
            cell.set_fontsize(7)
        axis.set_title("Resumo por configuração (10 ou mais execuções válidas)", pad=8)
        fig.text(
            0.08, 0.23,
            f"Referência sequencial: mediana {reference:.3f} s "
            f"(mín. {min(seq_times):.3f}, máx. {max(seq_times):.3f}); "
            f"geração mediana {generation:.3f} s. Os dados por execução "
            "e os tempos por rank estão em medicoes.csv; os arquivos .out "
            "originais são a fonte de auditoria.",
            fontsize=8.5, va="top", wrap=True)
        fig.text(
            0.08, 0.12,
            "Fontes: pacote Go github.com/mvneves/gompi; manual de uso do "
            "LAD/PUCRS. Os jobs 01-hello e lscpu foram concluídos antes das "
            "medições; o hello confirmou execução em dois nós."
            + (f" Saídas dos jobs {', '.join(map(str, incomplete_jobs))} "
               "foram preservadas no CSV, mas excluídas dos resumos por "
               "não apresentarem o tempo de todos os ranks."
               if incomplete_jobs else ""),
            fontsize=8, va="top", wrap=True)
        pdf.savefig(fig)
        plt.close(fig)

        fig, axis = plt.subplots(figsize=(8.27, 11.69))
        fig.suptitle("Speedup e Lei de Amdahl", fontsize=16, y=0.96)
        image = plt.imread(speedup_path)
        axis.imshow(image)
        axis.axis("off")
        fig.text(
            0.08, 0.18,
            f"Fração serial medida como geração de matrizes / tempo total "
            f"sequencial: {fraction:.4f} ({fraction * 100:.2f}%). "
            f"O teto de Amdahl correspondente é {amdahl:.2f}×. "
            f"Maior speedup medido: {summary[max(CONFIG_ORDER, key=lambda c: summary[c]['speedup'])]['speedup']:.2f}×. "
            "Diferenças em relação ao teto decorrem de comunicação MPI, "
            "distribuição/coleta, sincronização e contenção de memória; "
            "o teto é um limite idealizado, não uma previsão do speedup observado.",
            fontsize=9, va="top", wrap=True)
        pdf.savefig(fig)
        plt.close(fig)

        fig, axis = plt.subplots(figsize=(8.27, 11.69))
        fig.suptitle("Eficiência e escolha de configuração", fontsize=16, y=0.96)
        image = plt.imread(efficiency_path)
        axis.imshow(image)
        axis.axis("off")
        fig.text(
            0.08, 0.18,
            f"Menor tempo mediano: {fastest} ({fastest_row['tempo_total_mediana_s']:.3f} s; "
            f"speedup {fastest_row['speedup']:.2f}×). Maior eficiência: "
            f"{most_efficient} ({efficient_row['efficiency']:.3f}). "
            f"Como compromisso entre tempo e recursos, {most_efficient} "
            "é o ponto mais eficiente; para minimizar o tempo de uma execução, "
            f"a configuração observada mais rápida é {fastest}.",
            fontsize=9, va="top", wrap=True)
        pdf.savefig(fig)
        plt.close(fig)

        fig = plt.figure(figsize=(8.27, 11.69))
        fig.suptitle("Fases — distribuição entre nós", fontsize=16, y=0.96)
        axis = fig.add_axes([0.08, 0.43, 0.84, 0.42])
        phase = phase_chart(
            summary, NETWORK, "8 processos distribuídos em 1, 2 e 4 nós",
            CHART_DIR / "fases_rede.png")
        phase.savefig(CHART_DIR / "fases_rede.png", dpi=160)
        plt.close(phase)
        axis.imshow(plt.imread(CHART_DIR / "fases_rede.png"))
        axis.axis("off")
        network_phases = "; ".join(
            f"{config}: geração={summary[config]['tempo_geracao_s']:.3f}, "
            f"distribuição={summary[config]['tempo_distribuicao_s']:.3f}, "
            f"cálculo={summary[config]['tempo_calculo_s']:.3f}, "
            f"coleta={summary[config]['tempo_coleta_s']:.3f} s"
            for config in NETWORK
        )
        fig.text(
            0.08, 0.25,
            "Medianas por fase na série de rede: " + network_phases
            + ". A diferença entre configurações deve ser lida junto das "
            "fases: além da rede, a serialização/cópia de mensagens, a "
            "sincronização e o trabalho concentrado no rank 0 podem limitar "
            "a escalabilidade.",
            fontsize=9, va="top", wrap=True)
        pdf.savefig(fig)
        plt.close(fig)

        fig = plt.figure(figsize=(8.27, 11.69))
        fig.suptitle("Processos por nó, balanceamento e conclusões", fontsize=15, y=0.96)
        phase = phase_chart(
            summary, PROCESSES_PER_NODE, "Um nó: 8, 16 e 32 processos",
            CHART_DIR / "fases_processos_por_no.png")
        phase.savefig(CHART_DIR / "fases_processos_por_no.png", dpi=160)
        plt.close(phase)
        axis = fig.add_axes([0.08, 0.57, 0.84, 0.28])
        axis.imshow(plt.imread(CHART_DIR / "fases_processos_por_no.png"))
        axis.axis("off")

        p8, p16, p32 = [summary[c]["tempo_total_mediana_s"]
                        for c in PROCESSES_PER_NODE]
        q4 = (
            f"Com 8 núcleos físicos e 16 threads de hardware, os tempos "
            f"medianos para 8/16/32 processos foram {p8:.3f}/{p16:.3f}/"
            f"{p32:.3f} s. 16 processos usam Hyper-Threading; 32 ultrapassam "
            "as threads disponíveis e são oversubscribed. O resultado medido "
            "indica " + (
                "ganho ao usar 16 processos" if p16 < p8 else
                "nenhum ganho de tempo ao passar a 16 processos"
            ) + " e " + (
                "ganho adicional com 32 processos" if p32 < p16 else
                "nenhum ganho adicional ao oversubscribe 32 processos"
            ) + "."
        )
        q5 = (
            "Tempo de cálculo por rank: os valores individuais estão "
            "preservados em medicoes.csv. "
            + (f"A maior diferença entre medianas de ranks ocorreu em "
               f"{most_uneven}: {rank_spreads[most_uneven]:.3f} s. "
               if most_uneven else "Não foi possível estimar a dispersão por rank. ")
            + "O rank mais lento limita o fim do cálculo; o resto na divisão "
            "de linhas, a contenção de CPU/memória e a sobrecarga do rank 0 "
            "podem explicar diferenças."
        )
        q6 = (
            "Verificação de anomalias (limiar de 5% para speedup e 10% para "
            "coeficiente de variação): "
            + ("; ".join(anomalies) if anomalies else
               "nenhum caso acima dos limiares definidos foi detectado.")
        )
        ai = (
            "Uso de IA: Copilot foi utilizado para implementar e depurar o "
            "código MPI e scripts Slurm, estruturar a extração/análise dos "
            "resultados e preparar gráficos e rascunho do relatório. "
            "As medições foram executadas no Atlântica e devem ser conferidas "
            "nos arquivos .out originais."
        )
        fig.text(0.08, 0.52, q4 + "\n\n" + q5 + "\n\n" + q6 + "\n\n" + ai,
                 fontsize=8.2, va="top", wrap=True)
        pdf.savefig(fig)
        plt.close(fig)


def main():
    rows = load_runs()
    write_raw_csv(rows)
    summary, sequential, reference, generation, fraction = build_summary(rows)
    write_summary_csv(summary, sequential)
    create_report(rows, summary, sequential, reference, generation, fraction)
    create_detailed_report(
        rows, summary, sequential, reference, generation, fraction,
        CHART_DIR, REPORT)
    valid_counts = defaultdict(int)
    for row in rows:
        if row["validacao"] == "ok":
            valid_counts[row["configuracao"]] += 1
    print(f"CSV por execução: {RAW_CSV}")
    print(f"Resumo: {SUMMARY_CSV}")
    print(f"Gráficos: {CHART_DIR}")
    print(f"Relatório PDF: {REPORT}")
    for config in CONFIG_ORDER:
        print(f"{config}: {valid_counts[config]} execuções válidas")


if __name__ == "__main__":
    main()
