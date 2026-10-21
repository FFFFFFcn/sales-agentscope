package local.sales;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.Map;

/** Observer reads must not call models, reach upstream services or mutate persisted tasks. */
public final class InspectionContractCheck {
    private static void check(boolean ok, String message) { if (!ok) throw new AssertionError(message); }
    public static void main(String[] args) throws Exception {
        Path root = Files.createTempDirectory(Path.of(".tools"), "inspection-check-");
        HarnessServer server = null;
        try {
            Path auth = root.resolve("auth.json"), store = root.resolve("store.json");
            // An unreachable upstream makes accidental network access fail rather than pass silently.
            Files.writeString(auth, "{\"base_url\":\"http://127.0.0.1:1\"}");
            Files.writeString(store, """
                    {"creates":{},"customers":{"harness-one":{"customer_id":"harness-one","conversation_id":"local-one","display_name":"本地访客","created_at":"2026-10-13T00:00:00Z","control_version":0,"last_message_seq":0,"jobs":{},"last_job":null}},
                     "business_customers":{"testscope":{"scope":"testscope","customer_id":"42","conversation_id":"business-one","control_version":1,"last_message_seq":2,"jobs":{"request-one":{"request_id":"request-one","phase":"visible","created_at":"2026-10-14T00:00:00Z","completed_at":"2026-10-14T00:00:01Z","through_seq":1,"reply_text":"fixture private text","sync_receipt":{"message_id":"m1"}}},"last_job":"request-one"}}}
                    """);
            server = new HarnessServer(new BusinessGateway(auth, "", root.resolve("receipts.json")), store,
                    (scope, conversation, request, prompt) -> { throw new AssertionError("Observer must not call model"); });
            var before = HarnessStateStore.read(store);
            var json = new ObjectMapper().createObjectNode();
            var snapshot = server.dispatch("GET", "/api/harness/inspect", Map.of("limit", "10"), json);
            check(snapshot.path("customers").size() == 2 && snapshot.path("selected_scope").asText().equals("business-testscope"), "observed scope ordering");
            check(snapshot.path("status").path("reply").path("business_synced").asBoolean(), "business receipt projection");
            check(snapshot.path("status").path("reply").path("local_persisted").asBoolean(), "generated text persistence projection");
            check(!snapshot.toString().contains("fixture private text"), "observer excludes reply body");
            var local = server.dispatch("GET", "/api/harness/inspect", Map.of("customer_id", "harness-one"), json);
            check(local.path("selected_scope").asText().equals("harness-one") && local.path("event_page").path("items").isEmpty(), "local scope without fabricated events");
            try {
                server.dispatch("GET", "/api/harness/inspect", Map.of("scope_key", "harness-one", "request_id", "request-one"), json);
                throw new AssertionError("foreign request must reject");
            } catch (RuntimeException expected) { check(expected.getMessage().contains("不属于"), "request ownership rejection"); }
            check(before.equals(HarnessStateStore.read(store)), "inspection must not mutate task store");
            System.out.println("观察接口检查通过：本地/业务范围、请求隔离、回执区分、无伪造事件、无模型或上游调用、状态文件不变。");
        } finally {
            if (server != null) server.shutdown();
            try (var files = Files.walk(root)) { for (Path path : files.sorted(Comparator.reverseOrder()).toList()) Files.delete(path); }
        }
    }
}
