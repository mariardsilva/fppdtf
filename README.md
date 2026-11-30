# T2 - Processamento Paralelo com MPI

## Estrutura

- `sequencial/`: cópia da versão fornecida pelo professor.
- `paralelo/`: implementação MPI.
- `ambiente/`: exemplo 01-hello e job de ambiente.
- `paralelo/*.job`: jobs das configurações medidas.
- `medicoes.csv`: uma linha por execução, com tempos por rank e estado de validação.

## Compilação no cluster

No frontend do Atlântica, Go e OpenMPI já estão no `PATH`. Configure o
`pkg-config` do OpenMPI antes de compilar:

```bash
export PKG_CONFIG_PATH=/LADAPPs/OpenMPI/openmpi-4.1.1/lib/pkgconfig:${PKG_CONFIG_PATH:-}

cd sequencial
go build -o sequencial .

cd ../paralelo
go mod tidy
go build -o paralelo .

cd ../ambiente
go mod tidy
go build -o hello .
```

## Verificação do ambiente e submissão

```bash
cd ambiente
sbatch 01-hello.job
sbatch lscpu.job
```

Confira os arquivos de saída do Slurm e só então execute `bash submeter.sh` a partir
da raiz do projeto. Se a referência sequencial já foi executada, use
`bash submeter.sh --parallel-only`. O script aguarda quando já há dois jobs do
usuário ativos ou na fila.
Os jobs de medição usam nós exclusivos e executam 10 repetições. Preserve cada
arquivo `.out` sem edição.

Depois de copiar os `.out` para as pastas `sequencial/` e `paralelo/` no
computador local, com Python, NumPy e Matplotlib disponíveis, execute `python analisar.py`
na raiz para validar as repetições, preencher
`medicoes.csv`, gerar `resumo_configuracoes.csv`, os gráficos e o relatório
detalhado `relatorio.pdf` (seis páginas). A análise marca explicitamente
execuções sem tempos de cálculo de todos os ranks e não as inclui nos resumos.
O PDF responde individualmente às seis perguntas de análise do enunciado;
Python é utilizado somente nesse pós-processamento, não na aplicação nem nas
medições em MPI.

## Divisão do trabalho

O rank 0 gera A e B. As demais linhas de trabalho são divididas por blocos contíguos; os tamanhos são calculados com divisão inteira mais resto, garantindo funcionamento com N não divisível pelo número de processos.

Cada processo recebe a matriz B completa e seu bloco contíguo de A. O rank 0 mantém seu bloco local. Cada trabalhador calcula seu bloco de C com a função `multiplica` fornecida. Ao final, os trabalhadores enviam C e os tempos locais ao rank 0, que monta C completo e informa os tempos de distribuição e cálculo do rank mais lento antes de chamar `verifica`.

O tempo de coleta é cronometrado no rank 0 durante o recebimento dos resultados
e pode incluir espera por ranks que ainda estejam calculando; por isso as fases
não precisam somar exatamente o tempo total.

## Medições

Os resultados incluídos foram medidos em jobs reais no Atlântica. Os arquivos
`.out` originais são preservados nas pastas correspondentes; `medicoes.csv`
contém 120 execuções, sendo 110 válidas e 10 do piloto antigo 48716, que não
registrou o tempo do rank 0 e por isso está marcado como `incompleta_rank` e
excluído dos resumos. Há dez execuções válidas para a referência sequencial e
para cada configuração paralela.

`resumo_configuracoes.csv`, os gráficos em `graficos/` e `relatorio.pdf` foram
gerados a partir desses arquivos reais por `python analisar.py`; a composição
do relatório está em `relatorio_detalhado.py`. Para repetir a análise depois
de coletar novos `.out`, execute o comando na raiz do projeto; os arquivos CSV,
os gráficos e o relatório serão atualizados.
