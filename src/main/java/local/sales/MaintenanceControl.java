package local.sales;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;

/** A durable admission fence. Existing requests and their queued work finish before shutdown. */
final class MaintenanceControl {
    private static final ObjectMapper JSON = new ObjectMapper();
    private final Path file;
    private volatile boolean enabled;
    private boolean stopping;
    private int activeRequests;

    MaintenanceControl(Path stateDirectory) throws IOException {
        file = stateDirectory.resolve("maintenance.json");
        if (Files.exists(file)) {
            var saved = JSON.readTree(Files.readString(file));
            if (saved == null || !saved.path("enabled").isBoolean()) throw new IOException("invalid_maintenance_state");
            enabled = saved.path("enabled").asBoolean();
        }
    }
    final class Permit implements AutoCloseable {
        private boolean closed;
        @Override public void close() {
            synchronized (MaintenanceControl.this) {
                if (!closed) { closed = true; activeRequests--; }
            }
        }
    }
    synchronized Permit enter() {
        if (enabled) throw new Unavailable();
        activeRequests++;
        return new Permit();
    }
    synchronized void setEnabled(boolean next) throws IOException {
            if (stopping && !next) throw new IllegalStateException("server_stopping");
            // Once admission is closed, already accepted model and business work may drain.
            Path temp = Files.createTempFile(file.getParent(), "maintenance-", ".tmp");
            try {
                ObjectNode state = JSON.createObjectNode().put("enabled", next);
                Files.writeString(temp, state.toString());
                Files.move(temp, file, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
                enabled = next;
            } finally { Files.deleteIfExists(temp); }
    }
    boolean enabled() { return enabled; }
    synchronized int activeRequests() { return activeRequests; }
    synchronized void quiesce() { stopping = true; enabled = true; }
    static final class Unavailable extends RuntimeException {
        Unavailable() { super("maintenance_enabled"); }
    }
}
