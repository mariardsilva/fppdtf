# T2: versão MPI

```bash
export PKG_CONFIG_PATH=/LADAPPs/OpenMPI/openmpi-4.1.1/lib/pkgconfig:${PKG_CONFIG_PATH:-}
go mod tidy
go build -o paralelo .
mpirun -np 2 ./paralelo -n 500
```

Cada repetição deve usar `N=5000`, por exemplo:

```bash
mpirun -np 8 ./paralelo -n 5000
```
