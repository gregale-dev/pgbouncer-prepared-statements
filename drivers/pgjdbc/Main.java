// pgjdbc switches a PreparedStatement to a named server-side statement after
// it has run 5 times on a connection (prepareThreshold=5).
// Fix for PgBouncer in transaction mode: prepareThreshold=0.
import java.net.URI;
import java.sql.*;
import java.util.concurrent.atomic.*;

public class Main {
    public static void main(String[] args) throws Exception {
        String mode = System.getenv().getOrDefault("MODE", "default");
        URI u = URI.create(System.getenv("DATABASE_URL"));
        String jdbc = "jdbc:postgresql://" + u.getHost() + ":" + u.getPort() + u.getPath()
                + "?user=" + u.getUserInfo().split(":")[0];
        if (mode.equals("fixed")) jdbc += "&prepareThreshold=0";

        AtomicInteger ok = new AtomicInteger(), errors = new AtomicInteger();
        AtomicReference<String> first = new AtomicReference<>("");
        final String url = jdbc;
        Thread[] threads = new Thread[8];
        for (int w = 0; w < 8; w++) {
            final int ww = w;
            threads[w] = new Thread(() -> {
                try (Connection c = DriverManager.getConnection(url)) {
                    for (int i = 0; i < 50; i++) {
                        try (PreparedStatement ps = c.prepareStatement("select name from items where id = ?")) {
                            ps.setInt(1, (ww * 50 + i) % 100 + 1);
                            try (ResultSet rs = ps.executeQuery()) { rs.next(); }
                            ok.incrementAndGet();
                        } catch (SQLException e) {
                            errors.incrementAndGet();
                            first.compareAndSet("", e.getMessage().split("\n")[0]);
                        }
                    }
                } catch (SQLException e) {
                    errors.incrementAndGet();
                    first.compareAndSet("", e.getMessage().split("\n")[0]);
                }
            });
            threads[w].start();
        }
        for (Thread t : threads) t.join();
        System.out.printf("{\"driver\":\"pgjdbc\",\"mode\":\"%s\",\"ok\":%d,\"errors\":%d,\"first_error\":\"%s\"}%n",
                mode, ok.get(), errors.get(), first.get().replace("\\", "\\\\").replace("\"", "\\\""));
    }
}
