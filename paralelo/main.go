package main

import (
	"flag"
	"fmt"
	"math/rand"
	"os"
	"time"

	mpi "github.com/mvneves/gompi"
)

const semente = 42

const (
	tagB    = 1
	tagA    = 2
	tagC    = 3
	tagMeta = 4
)

func main() {
	nFlag := flag.Int("n", 5000, "dimensão das matrizes")
	flag.Parse()
	n := *nFlag

	mpi.Init()
	defer mpi.Finalize()

	world := mpi.NewComm(true)
	rank := world.GetRank()
	size := world.GetSize()

	if size < 1 {
		if rank == 0 {
			fmt.Println("Número de processos inválido")
		}
		return
	}

	world.Barrier()
	start := mpi.WTime()

	var A, B []float64
	var generation time.Duration

	if rank == 0 {
		t0 := time.Now()
		A, B = geraMatrizes(n)
		generation = time.Since(t0)
		host, _ := os.Hostname()
		fmt.Printf("Paralelo: N=%d, host=%s, processos=%d, rank0=%d\n", n, host, size, rank)
	}

	world.Barrier()

	first, end := blocoLinhas(n, size, rank)
	localRows := end - first

	distributionStart := mpi.WTime()
	if rank == 0 {
		for dest := 1; dest < size; dest++ {
			dfirst, dend := blocoLinhas(n, size, dest)
			world.Send(B, dest, tagB)
			world.Send(A[dfirst*n:dend*n], dest, tagA)
		}
		localA := A[first*n : end*n]
		A = localA
	} else {
		world.Recv(&B, 0, tagB)
		A = make([]float64, localRows*n)
		world.Recv(&A, 0, tagA)
	}
	distributionTime := mpi.WTime() - distributionStart

	world.Barrier()

	localC := make([]float64, localRows*n)
	calcStart := mpi.WTime()
	multiplica(A, B, localC, n)
	calcTime := mpi.WTime() - calcStart

	if rank == 0 {
		C := make([]float64, n*n)
		copy(C[first*n:end*n], localC)
		maxDistributionTime := distributionTime
		maxCalcTime := calcTime

		collectionStart := mpi.WTime()
		for src := 1; src < size; src++ {
			sfirst, send := blocoLinhas(n, size, src)
			CChunk := make([]float64, (send-sfirst)*n)
			world.Recv(&CChunk, src, tagC)
			copy(C[sfirst*n:send*n], CChunk)

			meta := make([]float64, 2)
			world.Recv(&meta, src, tagMeta)
			if meta[0] > maxCalcTime {
				maxCalcTime = meta[0]
			}
			if meta[1] > maxDistributionTime {
				maxDistributionTime = meta[1]
			}
			fmt.Printf("Tempo de cálculo rank %d: %.3f s\n", src, meta[0])
		}
		collectionTime := mpi.WTime() - collectionStart
		totalTime := mpi.WTime() - start

		fmt.Printf("Tempo de cálculo rank 0: %.3f s\n", calcTime)
		fmt.Printf("Tempo de geração:       %.3f s\n", generation.Seconds())
		fmt.Printf("Tempo de distribuição (máximo): %.3f s\n", maxDistributionTime)
		fmt.Printf("Tempo de cálculo (máximo):      %.3f s\n", maxCalcTime)
		fmt.Printf("Tempo de coleta:        %.3f s\n", collectionTime)
		fmt.Printf("Tempo total:            %.3f s\n", totalTime)

		verifica(C, n)
	} else {
		world.Send(localC, 0, tagC)
		meta := []float64{calcTime, distributionTime}
		world.Send(meta, 0, tagMeta)
	}
}

// blocoLinhas divide as linhas por partes contíguas e lida com N não divisível por P.
func blocoLinhas(n, size, rank int) (int, int) {
	base := n / size
	resto := n % size
	if rank < resto {
		return rank * (base + 1), rank*(base+1) + base + 1
	}
	offset := rank*base + resto
	return offset, offset + base
}

// geraMatrizes é a função inalterada da versão sequencial.
func geraMatrizes(n int) (A, B []float64) {
	rng := rand.New(rand.NewSource(semente))
	A = make([]float64, n*n)
	B = make([]float64, n*n)
	for i := range A {
		A[i] = rng.Float64()
	}
	for i := range B {
		B[i] = rng.Float64()
	}
	return A, B
}

// multiplica é a função inalterada da versão sequencial.
func multiplica(A, B, C []float64, n int) {
	linhas := len(A) / n
	for i := 0; i < linhas; i++ {
		ci := C[i*n : (i+1)*n]
		for j := range ci {
			ci[j] = 0
		}
		for k := 0; k < n; k++ {
			a := A[i*n+k]
			bk := B[k*n : (k+1)*n]
			for j := range ci {
				ci[j] += a * bk[j]
			}
		}
	}
}

// verifica é a função inalterada da versão sequencial.
func verifica(C []float64, n int) {
	fmt.Println("Verificação:")
	fmt.Printf("  C[0][0]     = %.15f\n", C[0])
	fmt.Printf("  C[0][N-1]   = %.15f\n", C[n-1])
	fmt.Printf("  C[N-1][0]   = %.15f\n", C[(n-1)*n])
	fmt.Printf("  C[N-1][N-1] = %.15f\n", C[(n-1)*n+n-1])
	soma := 0.0
	for _, v := range C {
		soma += v
	}
	fmt.Printf("  Checksum    = %.15f\n", soma)
}
