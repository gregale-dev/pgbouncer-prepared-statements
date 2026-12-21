// Npgsql only prepares when you ask: cmd.Prepare(), or Max Auto Prepare > 0.
// Default code is safe; prepared code breaks without max_prepared_statements.
// Npgsql's advice for PgBouncer is also No Reset On Close=true.
using System.Text.Json;
using Npgsql;

var mode = Environment.GetEnvironmentVariable("MODE") ?? "default";
var u = new Uri(Environment.GetEnvironmentVariable("DATABASE_URL")!);
var cs = $"Host={u.Host};Port={u.Port};Database={u.AbsolutePath.TrimStart('/')};Username={u.UserInfo.Split(':')[0]};Maximum Pool Size=8;No Reset On Close=true";
if (mode == "auto-prepare") cs += ";Max Auto Prepare=20;Auto Prepare Min Usages=2";
await using var ds = NpgsqlDataSource.Create(cs);

int ok = 0, errors = 0;
string first = "";
var gate = new object();
await Task.WhenAll(Enumerable.Range(0, 8).Select(w => Task.Run(async () =>
{
    for (var i = 0; i < 50; i++)
    {
        try
        {
            await using var cmd = ds.CreateCommand("select name from items where id = $1");
            cmd.Parameters.AddWithValue((w * 50 + i) % 100 + 1);
            await cmd.ExecuteScalarAsync();
            Interlocked.Increment(ref ok);
        }
        catch (Exception e)
        {
            Interlocked.Increment(ref errors);
            lock (gate) if (first == "") first = e.Message.Split('\n')[0];
        }
    }
})));
Console.WriteLine(JsonSerializer.Serialize(new { driver = "npgsql", mode, ok, errors, first_error = first }));
