// pgx v5 caches a named prepared statement per query by default
// (QueryExecModeCacheStatement). Fix: default_query_exec_mode=exec
// (or simple_protocol) in the connection string.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"strings"
	"sync"

	"github.com/jackc/pgx/v5/pgxpool"
)

func main() {
	mode := os.Getenv("MODE")
	url := os.Getenv("DATABASE_URL") + "?pool_max_conns=8"
	if mode == "fixed" {
		url += "&default_query_exec_mode=exec"
	}
	ctx := context.Background()
	pool, err := pgxpool.New(ctx, url)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	defer pool.Close()

	var mu sync.Mutex
	var ok, errs int
	var first string
	var wg sync.WaitGroup
	for w := 0; w < 8; w++ {
		wg.Add(1)
		go func(w int) {
			defer wg.Done()
			for i := 0; i < 50; i++ {
				var name string
				err := pool.QueryRow(ctx, "select name from items where id = $1", (w*50+i)%100+1).Scan(&name)
				mu.Lock()
				if err != nil {
					errs++
					if first == "" {
						first = strings.SplitN(err.Error(), "\n", 2)[0]
					}
				} else {
					ok++
				}
				mu.Unlock()
			}
		}(w)
	}
	wg.Wait()
	out, _ := json.Marshal(map[string]any{"driver": "pgx", "mode": mode, "ok": ok, "errors": errs, "first_error": first})
	fmt.Println(string(out))
}
