package local.sales;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import io.agentscope.core.event.AgentStartEvent;
import io.agentscope.core.event.TextBlockDeltaEvent;
import io.agentscope.core.event.ThinkingBlockDeltaEvent;
import io.agentscope.core.event.ToolCallDeltaEvent;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.Map;

/** Runs without model/network access; verifies persistence and observer scope boundaries. */
public final class EventJournalContractCheck {
    private static void check(boolean valid, String message) {
        if (!valid) throw new AssertionError(message);
    }
    public static void main(String[] args) throws Exception {
        Path temp = Files.createTempDirectory(Path.of(".tools"), "event-journal-check-");
        try {
            String secret = "sk-fixture-credential-12345678";
            EventJournal journal = new EventJournal(temp, secret);
            var start = new AgentStartEvent("conversation-a", "reply-a", "agent");
            start.withMetadata(Map.of("api_key", secret));
            journal.sdk("customer-a", "conversation-a", "request-a", start);
            journal.sdk("customer-a", "conversation-a", "request-a", new TextBlockDeltaEvent("reply-a", "block-a", "你好"));
            journal.sdk("customer-a", "conversation-a", "request-a", new ThinkingBlockDeltaEvent("reply-a", "thinking-a", "fixture-private-reasoning"));
            journal.sdk("customer-a", "conversation-a", "request-a", new ToolCallDeltaEvent("reply-a", "tool-a", "fixture-tool", "{\"api_key\":\"" + secret + "\"}"));
            journal.sdk("customer-a", "conversation-a", "request-b", new TextBlockDeltaEvent("reply-b", "block-b", "另一个请求"));
            journal.sdk("customer-b", "conversation-b", "request-a", new TextBlockDeltaEvent("reply-c", "block-c", "另一个客户"));
            ObjectNode jobs = new ObjectMapper().createObjectNode();
            var first = journal.page("customer-a", "conversation-a", "request-a", 0, 2, jobs);
            check(first.path("total").asInt() == 4 && first.path("items").size() == 2 && first.path("has_more").asBoolean(), "pagination or request isolation");
            check(first.path("items").get(0).path("id").asText().equals(start.getId()), "SDK event identity must be retained");
            var second = journal.page("customer-a", "conversation-a", "request-a", first.path("next_after_seq").asLong(), 2, jobs);
            check(second.path("items").size() == 2 && !second.path("has_more").asBoolean(), "pagination cursor must progress without duplicates");
            check(!second.toString().contains(secret) && !second.toString().contains("fixture-private-reasoning"), "sensitive payload projection");
            check(second.toString().contains("[REDACTED]") && second.path("items").get(0).path("payload").has("character_count"), "redaction and thinking progress metadata");
            check(journal.page("customer-a", "wrong-conversation", "request-a", 0, 100, jobs).path("items").isEmpty(), "conversation isolation");
            EventJournal reloaded = new EventJournal(temp, secret);
            check(reloaded.page("customer-a", "conversation-a", "request-a", 0, 100, jobs).path("total").asInt() == 4, "durable replay after reload");
            reloaded.sdk("customer-a", "conversation-a", "request-a", new TextBlockDeltaEvent("reply-a", "block-a", "恢复后的记录"));
            check(reloaded.page("customer-a", "conversation-a", "request-a", 5, 100, jobs).path("items").get(0).path("seq").asInt() == 6, "monotonic seq after reload");
            System.out.println("事件日志边界检查通过：SDK身份、请求/会话/客户隔离、分页、脱敏、推理进度、持久化和序号恢复。");
        } finally {
            try (var files = Files.walk(temp)) { for (Path path : files.sorted(Comparator.reverseOrder()).toList()) Files.delete(path); }
        }
    }
}
