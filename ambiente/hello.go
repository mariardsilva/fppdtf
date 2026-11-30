package main

import (
	"fmt"
	"os"

	mpi "github.com/mvneves/gompi"
)

func main() {
	mpi.Init()
	defer mpi.Finalize()

	world := mpi.NewComm(true)
	host, _ := os.Hostname()
	fmt.Printf("host=%s pid=%d rank=%d size=%d\n",
		host, os.Getpid(), world.GetRank(), world.GetSize())
}
