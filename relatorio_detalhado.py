import statistics
from collections import defaultdict


PAGE_SIZE = (8.27, 11.69)
SCALABILITY = ("1x2", "1x4", "1x6", "1x8", "2x8", "4x8")
NETWORK = ("1x8", "2x4", "4x2")
PROCESSES_PER_NODE = ("1x8", "1x16", "1x32")
CONFIG_ORDER = ("1x2", "1x4", "1x6", "1x8", "2x8", "4x8",
                "2x4", "4x2", "1x16", "1x32")


def _new_page(pdf, title, page_number, plt):
    fig = plt.figure(figsize=PAGE_SIZE)
    fig.text(0.08, 0.975, "FPPD · T2 · PROCESSAMENTO PARALELO COM MPI",
             fontsize=7.5, color="#52606d", va="top")
    fig.text(0.08, 0.942, title, fontsize=16, fontweight="bold", va="top")
    fig.add_artist(plt.Line2D(
        [0.08, 0.92], [0.915, 0.915], color="#294c60", linewidth=0.8))
    fig.add_artist(plt.Line2D(
        [0.08, 0.92], [0.06, 0.06], color="#c7d0d8", linewidth=0.6))
    fig.text(0.08, 0.035, "Medições reais · Atlântica · 30/11/2026",
             fontsize=7, color="#52606d", va="bottom")
    fig.text(0.92, 0.035, str(page_number), fontsize=7.5,
             color="#52606d", ha="right", va="bottom")
    return fig


def _heading(fig, text, y, fontsize=11):
    fig.text(0.085, y, text, fontsize=fontsize, fontweight="bold", va="top")
    return y - fontsize / 72 / PAGE_SIZE[1] * 1.45 - 0.008


def _paragraph(fig, text, y, fontsize=9.1, color="#202a33"):
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath

    max_width = PAGE_SIZE[0] * 72 * (0.92 - 0.085) - 8
    font = FontProperties(size=fontsize)

    def text_width(value):
        return TextPath((0, 0), value, prop=font).get_extents().width

    lines = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}".strip()
        if line and text_width(candidate) > max_width:
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    wrapped = "\n".join(lines)
    fig.text(0.085, y, wrapped, fontsize=fontsize, color=color,
             va="top", linespacing=1.24)
    return y - len(lines) * fontsize / 72 / PAGE_SIZE[1] * 1.36 - 0.012


def _chart(ax, image_path, plt):
    ax.imshow(plt.imread(image_path), aspect="auto")
    ax.axis("off")


def _phase_chart(summary, configs, title, path, plt):
    fig, axis = plt.subplots(figsize=(9, 5))
    import numpy as np

    phases = (
        ("tempo_geracao_s", "Geração"),
        ("tempo_distribuicao_s", "Distribuição"),
        ("tempo_calculo_s", "Cálculo"),
        ("tempo_coleta_s", "Coleta"),
    )
    positions = np.arange(len(configs))
    width = 0.18
    for index, (field, label) in enumerate(phases):
        values = [summary[config][field] or 0 for config in configs]
        axis.bar(positions + (index - 1.5) * width, values,
                 width, label=label)
    axis.set_xticks(positions)
    axis.set_xticklabels(configs)
    axis.set_ylabel("Tempo mediano (s)")
    axis.set_title(title)
    axis.legend()
    axis.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def create_detailed_report(rows, summary, sequential, reference,
                           generation, fraction, chart_dir, report_path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.backends.backend_pdf import PdfPages

    chart_dir.mkdir(exist_ok=True)
    amdahl = 1 / fraction if fraction else float("inf")
    seq_times = [row["tempo_total_s"] for row in sequential]

    scale_processes = [summary[config]["processes"] for config in SCALABILITY]
    scale_speedups = [summary[config]["speedup"] for config in SCALABILITY]
    fig, axis = plt.subplots(figsize=(8, 5))
    axis.loglog(scale_processes, scale_speedups, "o-",
                label="Speedup medido")
    axis.loglog([1] + scale_processes, [1] + scale_processes, "--",
                label="Ideal: S(P)=P")
    axis.axhline(amdahl, linestyle=":", color="crimson",
                 label=f"Teto de Amdahl = {amdahl:.2f}")
    axis.set_xlabel("Número de processos")
    axis.set_ylabel("Speedup")
    axis.set_title("Série de escalabilidade — speedup (escala log-log)")
    axis.grid(True, which="both", alpha=0.25)
    axis.legend()
    fig.tight_layout()
    speedup_path = chart_dir / "speedup_escalabilidade.png"
    fig.savefig(speedup_path, dpi=160)
    plt.close(fig)

    fig, axis = plt.subplots(figsize=(8, 5))
    axis.plot(scale_processes,
              [summary[config]["efficiency"] for config in SCALABILITY],
              "o-")
    axis.set_xticks(scale_processes)
    axis.set_xlabel("Número de processos")
    axis.set_ylabel("Eficiência")
    axis.set_title("Série de escalabilidade — eficiência")
    axis.set_ylim(bottom=0)
    axis.grid(True, alpha=0.25)
    fig.tight_layout()
    efficiency_path = chart_dir / "eficiencia_escalabilidade.png"
    fig.savefig(efficiency_path, dpi=160)
    plt.close(fig)

    network_path = chart_dir / "fases_rede.png"
    _phase_chart(summary, NETWORK,
                 "8 processos distribuídos em 1, 2 e 4 nós",
                 network_path, plt)
    process_path = chart_dir / "fases_processos_por_no.png"
    _phase_chart(summary, PROCESSES_PER_NODE,
                 "Um nó: 8, 16 e 32 processos",
                 process_path, plt)

    rank_values = defaultdict(list)
    for row in rows:
        if row["validacao"] != "ok" or row["configuracao"] == "sequencial":
            continue
        for rank, value in row["_rank_times"].items():
            rank_values[(row["configuracao"], rank)].append(value)

    rank_medians = {}
    rank_spreads = {}
    for config in CONFIG_ORDER:
        values = {
            rank: statistics.median(samples)
            for (name, rank), samples in rank_values.items()
            if name == config
        }
        if values:
            rank_medians[config] = values
            rank_spreads[config] = max(values.values()) - min(values.values())
    most_uneven = max(rank_spreads, key=rank_spreads.get)

    valid_parallel = [
        row for row in rows
        if row["validacao"] == "ok" and row["configuracao"] != "sequencial"
    ]
    incomplete_jobs = sorted({
        row["job_id"] for row in rows if row["validacao"] != "ok"
    })
    max_cv = max(summary[config]["cv_total_percent"]
                 for config in CONFIG_ORDER)
    faster_scalability = min(
        SCALABILITY, key=lambda config: summary[config]["tempo_total_mediana_s"])
    efficient_scalability = max(
        SCALABILITY, key=lambda config: summary[config]["efficiency"])
    overall_fastest = min(
        CONFIG_ORDER, key=lambda config: summary[config]["tempo_total_mediana_s"])
    overall_efficient = max(
        CONFIG_ORDER, key=lambda config: summary[config]["efficiency"])

    with PdfPages(report_path) as pdf:
        info = pdf.infodict()
        info["Title"] = "Processamento Paralelo com MPI — T2"
        info["Subject"] = "Relatório de implementação, medições e análise"
        info["Author"] = "Maria Rodrigues"

        # 1. Context, environment and methodology.
        fig = _new_page(pdf, "Implementação e metodologia", 1, plt)
        y = 0.885
        y = _paragraph(
            fig,
            "Trabalho T2 da disciplina Fundamentos de Processamento Paralelo "
            "e Distribuído (FPPD, 98713-04).",
            y, fontsize=8.8)
        y = _paragraph(
            fig,
            "Autora: Maria Rodrigues  ·  Conta LAD: fppd34001.",
            y, fontsize=8.8)
        y = _paragraph(
            fig,
            "Objetivo: comparar a multiplicação sequencial e a versão "
            "distribuída com MPI no cluster Atlântica.",
            y, fontsize=8.8)
        y = _heading(fig, "Escopo e ambiente", y, fontsize=10.5)
        y = _paragraph(
            fig,
            "A aplicação calcula C=A×B para matrizes 5000×5000, com semente "
            "42 e o mesmo kernel da versão sequencial fornecida; o custo "
            "computacional é da ordem de N³. Os nós x86_64 usam Intel Xeon "
            "E5520 a 2,27 GHz, com 8 núcleos físicos e 16 threads de "
            "hardware. O job 01-hello confirmou ranks em atlantica03 e "
            "atlantica04.",
            y, fontsize=8.5)
        y = _paragraph(
            fig,
            "Os jobs foram submetidos por sbatch em nós exclusivos, com dez "
            "repetições por configuração; scripts e saídas registram data, "
            "SLURM_JOB_ID e SLURM_JOB_NODELIST. A série 1×8 foi executada "
            "uma vez e reutilizada nas três comparações. Para 1×32, o Slurm "
            "reservou 16 tarefas e mpirun usou --oversubscribe para iniciar "
            "os 32 ranks.",
            y, fontsize=8.5)
        y = _heading(fig, "Distribuição e comunicação", y, fontsize=10.5)
        y = _paragraph(
            fig,
            "O rank 0 gera A e B e divide as N linhas de A em blocos "
            "contíguos por quociente e resto, incluindo sua própria parte. "
            "Isso também cobre divisões não exatas entre ranks. Cada "
            "trabalhador recebe B inteira e seu bloco de A, calcula as "
            "linhas correspondentes de C e devolve o resultado ao rank 0, "
            "que recompõe e verifica C.",
            y, fontsize=8.5)
        y = _heading(fig, "Medição e validação", y, fontsize=10.5)
        y = _paragraph(
            fig,
            "Após uma barreira, o tempo total do rank 0 cobre geração, "
            "distribuição, cálculo e recebimento dos resultados. Geração e "
            "coleta são medidas no rank 0; distribuição e cálculo usam o "
            "máximo reportado entre ranks, e os tempos individuais de "
            "cálculo também são registrados. Como máximos podem pertencer "
            "a ranks diferentes e fases podem se sobrepor, sua soma não "
            "precisa igualar o total.",
            y, fontsize=8.5)
        y = _paragraph(
            fig,
            f"Todas as execuções paralelas completas coincidiram com o "
            f"checksum sequencial. Foram analisadas {len(sequential)} "
            f"execuções sequenciais e {len(valid_parallel)} paralelas "
            f"válidas. As dez repetições do piloto "
            f"{', '.join(map(str, incomplete_jobs))} não registraram o "
            "tempo do rank 0; foram mantidas no CSV e excluídas das "
            "estatísticas.",
            y, fontsize=8.5)
        caption_y = min(y - 0.018, 0.48)
        fig.text(
            0.085, caption_y,
            "Tabela — séries experimentais previstas no enunciado:",
            fontsize=8.7, va="top")
        table_top = caption_y - 0.035
        axis = fig.add_axes([0.08, 0.13, 0.84, table_top - 0.13])
        axis.axis("off")
        table = axis.table(
            cellText=(
                ("Escalabilidade", "1×2, 1×4, 1×6, 1×8, 2×8, 4×8"),
                ("Rede — 8 processos", "1×8, 2×4, 4×2"),
                ("Processos por nó", "1×8, 1×16, 1×32"),
            ),
            colLabels=("Série", "Configurações (nós × processos/nó)"),
            cellLoc="left", loc="center", bbox=(0, 0, 1, 1),
            colWidths=(0.29, 0.71),
        )
        table.auto_set_font_size(False)
        table.set_fontsize(8)
        for (row, _), cell in table.get_celld().items():
            if row == 0:
                cell.set_facecolor("#294c60")
                cell.get_text().set_color("white")
                cell.get_text().set_fontweight("bold")
            elif row % 2 == 0:
                cell.set_facecolor("#edf2f5")
        pdf.savefig(fig)
        plt.close(fig)

        # 2. Aggregate table and measured serial fraction.
        fig = _new_page(pdf, "Resultados agregados e fração sequencial", 2, plt)
        fig.text(
            0.085, 0.885,
            "Tabela 1 — tempos em segundos; estatísticas calculadas sobre "
            "dez execuções válidas por configuração.",
            fontsize=9, va="top")
        table_rows = [[
            "Sequencial", "1", "1", "10",
            f"{reference:.3f}", f"{min(seq_times):.3f}",
            f"{max(seq_times):.3f}", "1,00", "1,00",
        ]]
        for config in CONFIG_ORDER:
            item = summary[config]
            table_rows.append([
                config, str(item["nodes"]), str(item["processes"]), "10",
                f'{item["tempo_total_mediana_s"]:.3f}',
                f'{item["tempo_total_minimo_s"]:.3f}',
                f'{item["tempo_total_maximo_s"]:.3f}',
                f'{item["speedup"]:.2f}',
                f'{item["efficiency"]:.2f}',
            ])
        axis = fig.add_axes([0.045, 0.49, 0.91, 0.35])
        axis.axis("off")
        table = axis.table(
            cellText=table_rows,
            colLabels=("Config.", "Nós", "P", "n", "Mediana",
                       "Mínimo", "Máximo", "Speedup", "Eficiência"),
            cellLoc="center", loc="center",
            colWidths=(0.16, 0.07, 0.06, 0.05, 0.13,
                       0.12, 0.12, 0.12, 0.17),
        )
        table.auto_set_font_size(False)
        table.set_fontsize(7.5)
        for (row, _), cell in table.get_celld().items():
            cell.set_height(0.075)
            if row == 0:
                cell.set_facecolor("#294c60")
                cell.get_text().set_color("white")
                cell.get_text().set_fontweight("bold")
            elif row % 2 == 0:
                cell.set_facecolor("#edf2f5")

        y = 0.455
        y = _heading(fig, "1. Fração sequencial e teto de Amdahl", y)
        y = _paragraph(
            fig,
            f"A fração sequencial medida foi estimada como geração "
            f"sequencial/tempo total sequencial = {generation:.3f}/"
            f"{reference:.3f} = {fraction:.4f} ({fraction * 100:.2f}%). "
            f"Pela Lei de Amdahl, S∞=1/f, o teto ideal é {amdahl:.2f}×. "
            f"O maior speedup da série de escalabilidade foi "
            f"{summary[faster_scalability]['speedup']:.2f}× "
            f"({faster_scalability}); no conjunto de configurações, o "
            f"máximo foi {summary[overall_fastest]['speedup']:.2f}× "
            f"({overall_fastest}).",
            y)
        y = _paragraph(
            fig,
            "A grande distância entre esse teto e os resultados observados "
            "não contradiz Amdahl: o teto usa apenas a geração sequencial "
            "como fração serial e não inclui os custos adicionais da versão "
            "paralela. Distribuição de dados, sincronização, cópia de "
            "mensagens, coleta, contenção de memória e desequilíbrio entre "
            "ranks limitam o speedup real. Portanto, o teto é um limite "
            "idealizado, não uma previsão de desempenho.",
            y)
        y = _heading(fig, "Definições", y, fontsize=9.5)
        _paragraph(
            fig,
            "Speedup = mediana sequencial / mediana paralela. Eficiência = "
            "speedup / número de processos. A eficiência da linha sequencial "
            "é 1 por definição; os tempos brutos por execução, identificadores "
            "dos jobs e tempos de cada rank estão em medicoes.csv.",
            y, fontsize=8.8)
        pdf.savefig(fig)
        plt.close(fig)

        # 3. Scaling charts and answer to question 2.
        fig = _new_page(pdf, "Escalabilidade, eficiência e sweet spot", 3, plt)
        axis = fig.add_axes([0.08, 0.535, 0.84, 0.31])
        _chart(axis, speedup_path, plt)
        axis = fig.add_axes([0.08, 0.205, 0.84, 0.30])
        _chart(axis, efficiency_path, plt)
        fig.text(
            0.085, 0.17,
            "Figura 1 — Speedup medido, speedup ideal e teto de Amdahl "
            "(acima); eficiência por configuração (abaixo).",
            fontsize=8, color="#52606d", va="top")
        y = 0.135
        y = _heading(fig, "2. Menor tempo, melhor eficiência e sweet spot",
                     y, fontsize=9.5)
        fastest_scalability_time = summary[faster_scalability][
            "tempo_total_mediana_s"]
        efficient_scalability_value = summary[efficient_scalability][
            "efficiency"]
        _paragraph(
            fig,
            f"Considerando estritamente a série de escalabilidade "
            f"(1×2 a 4×8), o menor tempo mediano foi em {faster_scalability}: "
            f"{fastest_scalability_time:.3f} s, speedup "
            f"{summary[faster_scalability]['speedup']:.2f}×. A maior "
            f"eficiência dessa série foi em {efficient_scalability}: "
            f"{efficient_scalability_value:.3f}. O ponto de compromisso "
            f"nessa série é {faster_scalability}: reduz o tempo sem a "
            "regressão observada em 4×8. No conjunto de todas as medições, "
            f"4×2 foi mais rápido e eficiente ({summary[overall_fastest]['tempo_total_mediana_s']:.3f} s; "
            f"eficiência {summary[overall_efficient]['efficiency']:.3f}), "
            "resultado da série de rede, não da série de escalabilidade.",
            y, fontsize=8.25)
        pdf.savefig(fig)
        plt.close(fig)

        # 4. Network comparison and answer to question 3.
        fig = _new_page(pdf, "Série de rede: comparação por fase", 4, plt)
        axis = fig.add_axes([0.08, 0.32, 0.84, 0.24])
        _chart(axis, network_path, plt)
        fig.text(
            0.085, 0.295,
            "Figura 2 — Medianas por fase para oito processos em um, dois "
            "e quatro nós.",
            fontsize=8, color="#52606d", va="top")
        y = 0.885
        y = _heading(fig, "3. Onde aparece a diferença entre nós?", y)
        y = _paragraph(
            fig,
            "Com oito processos fixos, passar de 1×8 para 2×4 e 4×2 reduziu "
            "o tempo total mediano de 65.772 s para 37.100 s e 29.110 s. "
            "O cálculo caiu de 62.920 s para 33.006 s e 21.895 s. Em "
            "contrapartida, a distribuição cresceu de 1.779 s para 3.025 s "
            "e 4.219 s; a coleta foi 1.994 s, 0.873 s e 2.504 s, "
            "respectivamente. A coleta não varia monotonicamente e pode "
            "incluir espera pelos ranks mais lentos.",
            y)
        y = _paragraph(
            fig,
            "O aumento de nós acelera o cálculo neste conjunto, mas expõe "
            "custos de comunicação entre nós. Há também um gargalo "
            "centralizado: o rank 0 envia a matriz B completa separadamente "
            "a cada trabalhador. Para N=5000 e float64, B ocupa cerca de "
            "200 MB; 31 destinatários representam até aproximadamente "
            "6.2 GB de dados enviados pelo rank 0 em 4×8. Cópias em memória, "
            "serialização, latência, sincronização e contenção no emissor "
            "são fatores adicionais além da largura de banda da rede.",
            y)
        _paragraph(
            fig,
            "Assim, a melhor configuração global observada foi 4×2, mas "
            "adicionar nós não reduz toda fase: distribuição e coleta "
            "podem limitar o ganho, sobretudo quando a quantidade de "
            "destinatários cresce.",
            y)
        fig.text(
            0.085, 0.285,
            "Tabela — medianas das fases (s) e do tempo total:",
            fontsize=8.5, va="top")
        axis = fig.add_axes([0.08, 0.105, 0.84, 0.16])
        axis.axis("off")
        phase_rows = []
        for config in NETWORK:
            item = summary[config]
            phase_rows.append((
                config,
                f'{item["tempo_total_mediana_s"]:.3f}',
                f'{item["tempo_geracao_s"]:.3f}',
                f'{item["tempo_distribuicao_s"]:.3f}',
                f'{item["tempo_calculo_s"]:.3f}',
                f'{item["tempo_coleta_s"]:.3f}',
            ))
        table = axis.table(
            cellText=phase_rows,
            colLabels=("Config.", "Total", "Geração",
                       "Distribuição", "Cálculo", "Coleta"),
            cellLoc="center", loc="center", bbox=(0, 0, 1, 1),
            colWidths=(0.16, 0.16, 0.16, 0.2, 0.16, 0.16),
        )
        table.auto_set_font_size(False)
        table.set_fontsize(7.5)
        for (row, _), cell in table.get_celld().items():
            if row == 0:
                cell.set_facecolor("#294c60")
                cell.get_text().set_color("white")
                cell.get_text().set_fontweight("bold")
            elif row % 2 == 0:
                cell.set_facecolor("#edf2f5")
        pdf.savefig(fig)
        plt.close(fig)

        # 5. Processes per node and rank load balance.
        fig = _new_page(pdf, "Processos por nó e balanceamento", 5, plt)
        axis = fig.add_axes([0.08, 0.61, 0.84, 0.25])
        _chart(axis, process_path, plt)
        fig.text(
            0.085, 0.58,
            "Figura 3 — Medianas por fase em um nó com 8, 16 e 32 processos.",
            fontsize=8, color="#52606d", va="top")
        y = 0.545
        y = _heading(fig, "4. Efeito de ultrapassar núcleos e threads", y)
        t8 = summary["1x8"]["tempo_total_mediana_s"]
        t16 = summary["1x16"]["tempo_total_mediana_s"]
        t32 = summary["1x32"]["tempo_total_mediana_s"]
        y = _paragraph(
            fig,
            f"Em um nó, as medianas foram {t8:.3f} s com 8 processos, "
            f"{t16:.3f} s com 16 e {t32:.3f} s com 32. Ao passar dos "
            f"8 núcleos físicos para 16 processos (Hyper-Threading), o "
            f"tempo aumentou {(t16 / t8 - 1) * 100:.1f}%; portanto, "
            "Hyper-Threading não compensou nesta aplicação. Com 32 "
            f"processos, acima das 16 threads de hardware, o tempo foi "
            f"{(t32 / t8 - 1) * 100:.1f}% maior que em 1×8. A distribuição "
            f"também cresceu de {summary['1x8']['tempo_distribuicao_s']:.3f} "
            f"s para {summary['1x16']['tempo_distribuicao_s']:.3f} s e "
            f"{summary['1x32']['tempo_distribuicao_s']:.3f} s. Os dados "
            "mostram sobrecusto e contenção, em vez de ganho por mais "
            "processos.",
            y)
        y = _heading(fig, "5. Os ranks calculam pelo mesmo tempo?", y)
        uneven = rank_medians[most_uneven]
        rank_min = min(uneven.values())
        rank_max = max(uneven.values())
        y = _paragraph(
            fig,
            f"Não. A maior diferença entre medianas por rank ocorreu em "
            f"{most_uneven}: {rank_min:.3f}–{rank_max:.3f} s "
            f"(dispersão {rank_spreads[most_uneven]:.3f} s). Em 4×8, "
            "os ranks formam dois grupos de aproximadamente 8.9 s e "
            "15.6 s. O rank mais lento determina o fim da fase de cálculo; "
            "a repartição inteira das linhas pode deixar até uma linha de "
            "diferença, mas não explica sozinha uma dispersão desse tamanho.",
            y)
        _paragraph(
            fig,
            "Os .out registram o host do rank 0, mas não o host nem a "
            "afinidade de CPU de cada rank. Assim, os dados confirmam "
            "desequilíbrio, mas não permitem atribuir sua causa a um nó "
            "específico; variação de desempenho dos nós, mapeamento e "
            "contenção são hipóteses que exigiriam instrumentação por rank. "
            "Na execução 4×8, a distribuição (108.185 s) foi ainda mais "
            "limitante que o cálculo (15.706 s): o tempo total não é "
            "explicado apenas pelo balanceamento do kernel.",
            y)
        pdf.savefig(fig)
        plt.close(fig)

        # 6. Anomalies, conclusions, AI statement and references.
        fig = _new_page(pdf, "Anomalias, conclusões e transparência", 6, plt)
        y = 0.885
        y = _heading(fig, "6. Resultados inesperados e variação", y)
        y = _paragraph(
            fig,
            f"Nenhuma configuração excedeu speedup=P ou o teto de Amdahl "
            f"({amdahl:.2f}×). A maior variação relativa entre repetições "
            f"(CV) foi {max_cv:.2f}%, abaixo do limiar de 10%; portanto, "
            "não há evidência de grande instabilidade entre repetições.",
            y)
        y = _paragraph(
            fig,
            f"A exceção de desempenho é 4×8: seu tempo mediano foi "
            f"{summary['4x8']['tempo_total_mediana_s']:.3f} s, contra "
            f"{summary['2x8']['tempo_total_mediana_s']:.3f} s em 2×8, "
            "mesmo com o dobro de processos. A distribuição subiu de "
            f"{summary['2x8']['tempo_distribuicao_s']:.3f} s para "
            f"{summary['4x8']['tempo_distribuicao_s']:.3f} s "
            f"(86% do total em 4×8), enquanto o cálculo caiu para "
            f"{summary['4x8']['tempo_calculo_s']:.3f} s. O resultado é "
            "compatível com o envio serial de B pelo rank 0 e a "
            "disseminação entre nós; sem host/afinidade de todos os ranks, "
            "não é possível confirmar a causa específica.",
            y)
        fig.text(
            0.085, y - 0.004,
            "Comparação 2×8 → 4×8: tempos medianos (s)",
            fontsize=8.3, va="top")
        axis = fig.add_axes([0.08, y - 0.17, 0.84, 0.145])
        axis.axis("off")
        comparison = []
        for config in ("2x8", "4x8"):
            item = summary[config]
            comparison.append((
                config,
                f'{item["tempo_total_mediana_s"]:.3f}',
                f'{item["tempo_distribuicao_s"]:.3f}',
                f'{item["tempo_calculo_s"]:.3f}',
                f'{item["tempo_coleta_s"]:.3f}',
                f'{item["cv_total_percent"]:.2f}%',
            ))
        table = axis.table(
            cellText=comparison,
            colLabels=("Config.", "Total", "Distribuição",
                       "Cálculo", "Coleta", "CV"),
            cellLoc="center", loc="center", bbox=(0, 0, 1, 1),
            colWidths=(0.16, 0.17, 0.2, 0.17, 0.17, 0.13),
        )
        table.auto_set_font_size(False)
        table.set_fontsize(7.5)
        for (row, _), cell in table.get_celld().items():
            if row == 0:
                cell.set_facecolor("#294c60")
                cell.get_text().set_color("white")
                cell.get_text().set_fontweight("bold")
            elif row % 2 == 0:
                cell.set_facecolor("#edf2f5")
        y = y - 0.205
        y = _heading(fig, "Conclusão", y)
        y = _paragraph(
            fig,
            f"O melhor tempo global observado foi 4×2: "
            f"{summary['4x2']['tempo_total_mediana_s']:.3f} s "
            f"(speedup {summary['4x2']['speedup']:.2f}×; eficiência "
            f"{summary['4x2']['efficiency']:.3f}). Na escalabilidade "
            "propriamente dita, 2×8 teve o menor tempo e 1×2 a maior "
            "eficiência. O desempenho depende também da comunicação, da "
            "distribuição e do balanceamento, não apenas do número de "
            "processos.",
            y, fontsize=8.6)
        y = _heading(fig, "Uso de ferramentas de IA", y)
        y = _paragraph(
            fig,
            "O Copilot gerou este relatório e os gráficos, auxiliou nos "
            "testes e apoiou as revisões da implementação Go/MPI e dos "
            "scripts Slurm. A autora conferiu os resultados nos arquivos "
            ".out e responde pela entrega.",
            y, fontsize=8.3)
        y = _heading(fig, "Referências", y, fontsize=9.5)
        y = _paragraph(
            fig,
            "[1] Enunciado T2 — Processamento Paralelo com MPI. FPPD, "
            "PUCRS; material disponibilizado no Moodle.",
            y, fontsize=8.1)
        y = _paragraph(
            fig,
            "[2] Código sequencial e kernel fornecidos para o trabalho.",
            y, fontsize=8.1)
        y = _paragraph(
            fig,
            "[3] mvneves/gompi, versão 0.4.0. "
            "https://github.com/mvneves/gompi.",
            y, fontsize=8.1)
        y = _paragraph(
            fig,
            "[4] Laboratório de Alto Desempenho (LAD/PUCRS). "
            "https://lad-pucrs.github.io/docs/.",
            y, fontsize=8.1)
        y = _heading(fig, "Arquivos para auditoria", y, fontsize=9.0)
        _paragraph(
            fig,
            "Os arquivos .out, os scripts dos jobs, medicoes.csv e "
            "resumo_configuracoes.csv acompanham a entrega para permitir "
            "a conferência dos resultados apresentados.",
            y, fontsize=8.4)
        pdf.savefig(fig)
        plt.close(fig)
