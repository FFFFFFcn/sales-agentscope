package local.sales;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.HashMap;
import java.util.Map;
import java.util.Properties;

/** Offline checks; every written file lives in an isolated OS temporary directory. */
public final class ProductionConfigContractCheck {
    private static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }
    @FunctionalInterface interface Checked { void run() throws Exception; }
    private static void rejects(Checked action, String message) throws Exception {
        try { action.run(); }
        catch (IllegalArgumentException | IOException expected) { return; }
        throw new AssertionError(message);
    }

    public static void main(String[] args) throws Exception {
        if (args.length == 2 && args[0].equals("lease-probe")) {
            try (InstanceLease ignored = InstanceLease.acquire(Path.of(args[1]))) { System.exit(2); }
            catch (IOException expected) { return; }
        }
        if (args.length == 2 && args[0].equals("lease-acquire")) {
            try (InstanceLease ignored = InstanceLease.acquire(Path.of(args[1]))) { return; }
        }
        Path temp = Files.createTempDirectory("sales-production-config-");
        try {
            Properties properties = new Properties();
            properties.setProperty("sales.release.file", temp.resolve("missing.json").toString());
            ProductionConfig defaults = ProductionConfig.from(properties, Map.of());
            check(defaults.bindHost().equals("127.0.0.1") && defaults.bindPort() == 8098, "development binding");
            check(defaults.allowOrigin(null), "missing Origin permits authenticated proxy and CLI clients");
            check(defaults.allowOrigin("http://localhost:5178") && defaults.allowOrigin("http://127.0.0.1:5178"), "development origins");
            check(!defaults.allowOrigin("") && !defaults.allowOrigin("null") && !defaults.allowOrigin("http://localhost:5178.evil"), "reject invalid origins");
            Map<String, String> environment = new HashMap<>();
            environment.put("SALES_BIND_HOST", "0.0.0.0");
            environment.put("SALES_BIND_PORT", "9000");
            environment.put("SALES_ALLOWED_ORIGINS", "https://ai-dev.xcjk.com:8090");
            ProductionConfig configured = ProductionConfig.from(properties, environment);
            check(configured.bindPort() == 9000 && configured.bindHost().equals("0.0.0.0"), "environment binding");
            check(configured.allowOrigin("https://ai-dev.xcjk.com:8090"), "exact production Origin");
            for (String other : new String[]{"https://ai-dev.xcjk.com", "https://ai-dev.xcjk.com:8091", "http://ai-dev.xcjk.com:8090", "https://evil.ai-dev.xcjk.com:8090"}) {
                check(!configured.allowOrigin(other), "Origin must match exactly");
            }
            properties.setProperty("sales.bind.port", "8123");
            check(ProductionConfig.from(properties, environment).bindPort() == 8123, "system properties take priority");
            properties.remove("sales.bind.port");
            for (String invalid : new String[]{"*", "https://*.example.com", "https://example.com/", "https://example.com/a", "https://user@example.com", "https://example.com?x=1", "https://example.com#x", "https://example.com:443", "http://example.com:80", "https://example.com:0", "https://example.com:65536", "https://EXAMPLE.com", "HTTPS://example.com", "https://example.com:", "https://example.com:08090", "null", "", "https://example.com,"}) {
                environment.put("SALES_ALLOWED_ORIGINS", invalid);
                rejects(() -> ProductionConfig.from(properties, environment), "invalid origin configuration was accepted");
            }
            environment.put("SALES_ALLOWED_ORIGINS", "https://ai-dev.xcjk.com:8090");
            for (String invalidPort : new String[]{"0", "65536", "abc"}) {
                environment.put("SALES_BIND_PORT", invalidPort);
                rejects(() -> ProductionConfig.from(properties, environment), "invalid port accepted");
            }
            environment.put("SALES_BIND_PORT", "8098");
            environment.put("SALES_ENV", "production");
            rejects(() -> ProductionConfig.from(properties, environment), "production edge authentication declaration required");
            environment.put("SALES_EDGE_AUTH_REQUIRED", "true");
            rejects(() -> ProductionConfig.from(properties, environment), "production maintenance token required");
            environment.put("SALES_MAINTENANCE_TOKEN", "fixture-maintenance-token");
            rejects(() -> ProductionConfig.from(properties, environment), "production release metadata required");
            Path release = temp.resolve("release.json");
            properties.setProperty("sales.release.file", release.toString());
            Files.writeString(release, "{\"release_id\":\"release-20261016\",\"source_sha256\":\"" + "a".repeat(64) + "\",\"private_field\":\"fixture-private\"}");
            configured = ProductionConfig.from(properties, environment);
            check(configured.production() && configured.releaseMetadata().size() == 2, "only release identity is exposed");
            check(configured.releaseMetadata().get("release_id").equals("release-20261016"), "release identity readback");
            check(!configured.releaseMetadata().containsKey("private_field"), "private metadata excluded");
            for (String unsafe : new String[]{"http://example.com:8090", "https://localhost:8090", "https://127.0.0.1:8090"}) {
                environment.put("SALES_ALLOWED_ORIGINS", unsafe);
                rejects(() -> ProductionConfig.from(properties, environment), "unsafe production Origin accepted");
            }
            environment.remove("SALES_ALLOWED_ORIGINS");
            rejects(() -> ProductionConfig.from(properties, environment), "production must configure Origin explicitly");
            environment.put("SALES_ALLOWED_ORIGINS", "https://ai-dev.xcjk.com:8090");
            Files.writeString(release, "{\"release_id\":\"release\",\"source_sha256\":\"invalid\"}");
            rejects(() -> ProductionConfig.from(properties, environment), "invalid release digest accepted");

            Path state = temp.resolve("state");
            try (InstanceLease first = InstanceLease.acquire(state)) {
                rejects(() -> { try (InstanceLease ignored = InstanceLease.acquire(state)) {} }, "same-process lease conflict");
                Process probe = new ProcessBuilder(Path.of(System.getProperty("java.home"), "bin", "java").toString(),
                        "-cp", System.getProperty("java.class.path"), ProductionConfigContractCheck.class.getName(),
                        "lease-probe", state.toString()).inheritIO().start();
                check(probe.waitFor() == 0, "cross-process lease conflict");
            }
            try (InstanceLease reacquired = InstanceLease.acquire(state)) { check(Files.exists(state.resolve("runtime.lock")), "lease released without unlinking lock inode"); }
            Process afterRelease = new ProcessBuilder(Path.of(System.getProperty("java.home"), "bin", "java").toString(),
                    "-cp", System.getProperty("java.class.path"), ProductionConfigContractCheck.class.getName(),
                    "lease-acquire", state.toString()).inheritIO().start();
            check(afterRelease.waitFor() == 0, "another process can acquire released lease");
            System.out.println("Production configuration contracts passed: precise origins, precedence, startup checks, release projection, process lease competition and release.");
        } finally {
            try (var paths = Files.walk(temp)) {
                for (Path path : paths.sorted(Comparator.reverseOrder()).toList()) Files.delete(path);
            }
        }
    }
}
