package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.Map;
import java.util.Properties;
import java.util.Set;

/** Startup-only configuration. No credentials are included in its public metadata. */
public final class ProductionConfig {
    private final String bindHost;
    private final int bindPort;
    private final Set<String> allowedOrigins;
    private final boolean production;
    private final Map<String, String> releaseMetadata;

    private ProductionConfig(String bindHost, int bindPort, Set<String> allowedOrigins,
                             boolean production, Map<String, String> releaseMetadata) {
        this.bindHost = bindHost;
        this.bindPort = bindPort;
        this.allowedOrigins = Set.copyOf(allowedOrigins);
        this.production = production;
        this.releaseMetadata = Map.copyOf(releaseMetadata);
    }

    public static ProductionConfig load() throws IOException {
        return from(System.getProperties(), System.getenv());
    }

    public static ProductionConfig from(Properties properties, Map<String, String> environment) throws IOException {
        boolean production = "production".equals(value(properties, environment, "sales.env", "SALES_ENV", "development"));
        if (production && !"true".equals(value(properties, environment, "sales.edge.auth.required", "SALES_EDGE_AUTH_REQUIRED", "false"))) {
            throw new IllegalArgumentException("Production requires SALES_EDGE_AUTH_REQUIRED=true");
        }
        if (production && value(properties, environment, "sales.maintenance.token", "SALES_MAINTENANCE_TOKEN", "").isBlank()) {
            throw new IllegalArgumentException("Production requires SALES_MAINTENANCE_TOKEN");
        }
        String host = value(properties, environment, "sales.bind.host", "SALES_BIND_HOST", "127.0.0.1");
        if (host.isBlank() || !host.equals(host.trim()) || host.contains("/") || host.contains(" ") || host.contains("\n")) {
            throw new IllegalArgumentException("Invalid sales.bind.host");
        }
        int port;
        try {
            port = Integer.parseInt(value(properties, environment, "sales.bind.port", "SALES_BIND_PORT", "8098"));
        } catch (NumberFormatException failure) {
            throw new IllegalArgumentException("Invalid sales.bind.port");
        }
        if (port < 1 || port > 65535) throw new IllegalArgumentException("Invalid sales.bind.port");
        String configuredOrigins = value(properties, environment, "sales.allowed.origins", "SALES_ALLOWED_ORIGINS", null);
        if (production && (configuredOrigins == null || configuredOrigins.isBlank())) {
            throw new IllegalArgumentException("Production requires sales.allowed.origins");
        }
        String originList = configuredOrigins == null ? "http://127.0.0.1:5178,http://localhost:5178" : configuredOrigins;
        Set<String> origins = new LinkedHashSet<>();
        for (String item : originList.split(",", -1)) {
            String origin = item.trim();
            if (!validOrigin(origin)) throw new IllegalArgumentException("Invalid sales.allowed.origins entry");
            URI uri = URI.create(origin);
            String originHost = uri.getHost();
            if (production && (!"https".equals(uri.getScheme()) || isLocalHost(originHost))) {
                throw new IllegalArgumentException("Production origins must use HTTPS and a non-local hostname");
            }
            origins.add(origin);
        }
        Path releaseFile = Path.of(value(properties, environment, "sales.release.file", "SALES_RELEASE_FILE", "release.json"));
        Map<String, String> metadata = readRelease(releaseFile, production);
        return new ProductionConfig(host, port, origins, production, metadata);
    }

    private static String value(Properties properties, Map<String, String> environment,
                                String property, String variable, String fallback) {
        String configured = properties.getProperty(property);
        return configured != null ? configured : environment.getOrDefault(variable, fallback);
    }

    static boolean validOrigin(String origin) {
        if (origin == null || origin.isBlank() || origin.indexOf('*') >= 0) return false;
        try {
            URI uri = URI.create(origin);
            String scheme = uri.getScheme();
            String host = uri.getHost();
            int port = uri.getPort();
            if (!("http".equals(scheme) || "https".equals(scheme)) || host == null ||
                    !host.equals(host.toLowerCase(java.util.Locale.ROOT)) || uri.getRawUserInfo() != null ||
                    uri.getRawQuery() != null || uri.getRawFragment() != null ||
                    (uri.getRawPath() != null && !uri.getRawPath().isEmpty()) ||
                    port == 0 || port > 65535 || (port == 80 && "http".equals(scheme)) ||
                    (port == 443 && "https".equals(scheme))) return false;
            String canonical = scheme + "://" + host + (port < 0 ? "" : ":" + port);
            return origin.equals(canonical) && origin.equals(uri.toASCIIString());
        } catch (IllegalArgumentException failure) {
            return false;
        }
    }

    private static boolean isLocalHost(String host) {
        return host.equals("localhost") || host.endsWith(".localhost") || host.startsWith("127.") ||
                host.equals("0.0.0.0") || host.equals("[::1]") || host.equals("[::]");
    }

    private static Map<String, String> readRelease(Path file, boolean required) throws IOException {
        if (!Files.exists(file)) {
            if (required) throw new IOException("Production release metadata file is missing");
            return Map.of();
        }
        if (!Files.isRegularFile(file) || Files.size(file) > 65536) throw new IOException("Invalid release metadata file");
        JsonNode node = new ObjectMapper().readTree(file.toFile());
        Map<String, String> result = new LinkedHashMap<>();
        for (String field : new String[]{"release_id", "source_sha256"}) {
            JsonNode entry = node == null ? null : node.get(field);
            if (entry != null && entry.isTextual()) result.put(field, entry.textValue());
        }
        if (required && (!result.getOrDefault("release_id", "").matches("[A-Za-z0-9][A-Za-z0-9._-]{0,127}") ||
                !result.getOrDefault("source_sha256", "").matches("[a-f0-9]{64}"))) {
            throw new IOException("Production release metadata requires valid release_id and source_sha256");
        }
        return result;
    }

    /** Missing Origin supports same-site proxy and non-browser clients; edge authentication is mandatory. */
    public boolean allowOrigin(String origin) { return origin == null || (validOrigin(origin) && allowedOrigins.contains(origin)); }
    public String bindHost() { return bindHost; }
    public int bindPort() { return bindPort; }
    public boolean production() { return production; }
    public Set<String> allowedOrigins() { return allowedOrigins; }
    public Map<String, String> releaseMetadata() { return releaseMetadata; }
}
