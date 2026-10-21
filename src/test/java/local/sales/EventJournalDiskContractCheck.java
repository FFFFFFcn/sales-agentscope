package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.BufferedWriter;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.Comparator;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;

/** Offline disk-history contract. Run with -Xmx64m; all fixtures live in a new temporary directory. */
public final class EventJournalDiskContractCheck {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final int LARGE_ROWS = 30_000;
    private static final String AT = "2026-10-20T01:00:00Z";

    private static ObjectNode obj(Object... pairs) {
        ObjectNode result = JSON.createObjectNode();
        for (int i = 0; i < pairs.length; i += 2)
            result.set((String) pairs[i], JSON.valueToTree(pairs[i + 1]));
        return result;
    }

    private static void check(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }

    private static ObjectNode row(long seq, String cid, String conversation, String request,
                                  String id, String type, String text) {
        return obj("seq", seq, "id", id, "customer_id", cid,
                "conversation_id", conversation, "request_id", request,
                "created_at", AT, "observed_at", AT, "source", "python",
                "type", type, "payload", obj("text", text));
    }

    private static void write(BufferedWriter writer, ObjectNode row) throws IOException {
        writer.write(JSON.writeValueAsString(row));
        writer.newLine();
    }

    private static byte[] digest(Path path) throws Exception {
        MessageDigest sha = MessageDigest.getInstance("SHA-256");
        byte[] buffer = new byte[16 * 1024];
        try (var input = Files.newInputStream(path)) {
            for (int count; (count = input.read(buffer)) != -1;) sha.update(buffer, 0, count);
        }
        return sha.digest();
    }

    private static JsonNode summary(JsonNode page, String request) {
        for (JsonNode candidate : page.path("requests"))
            if (candidate.path("request_id").asText().equals(request)) return candidate;
        throw new AssertionError("missing request summary: " + request);
    }

    private static void smallContracts(Path directory) throws Exception {
        Files.createDirectories(directory);
        Path file = directory.resolve("customer-a.jsonl");
        try (var writer = Files.newBufferedWriter(file, StandardCharsets.UTF_8)) {
            writer.newLine();
            write(writer, row(1, "customer-a", "conversation-main", "request-one", "one", "TEXT", "中文正文🙂"));
            writer.write("  \t\n");
            write(writer, row(2, "customer-a", "conversation-other", "request-one", "other", "TEXT", "隔离会话"));
            write(writer, row(3, "customer-a", "conversation-main", "request-two", "three", "TEXT", "第二请求"));
            write(writer, row(4, "customer-a", "conversation-main", "manual-failed", "four", "DISEASE_SAVE_FAILED", "保存失败"));
            write(writer, row(5, "customer-a", "conversation-main", "request-one", "old-python-id", "TEXT", "旧事件"));
            write(writer, row(6, "customer-a", "conversation-main", "manual-success", "six", "DISEASE_SAVE_COMPLETED", "保存完成"));
            write(writer, row(7, "customer-a", "conversation-main", "request-one", "seven", "TEXT", "最后正文"));
        }
        Files.writeString(directory.resolve("customer-b.jsonl"),
                row(1, "customer-b", "conversation-main", "request-one", "foreign", "DISEASE_SAVE_FAILED", "其他客户") + "\n",
                StandardCharsets.UTF_8);
        byte[] before = digest(file);
        ObjectNode jobs = obj("request-one", obj("request_id", "request-one", "created_at", "2026-10-19T01:00:00Z", "phase", "visible", "through_seq", 12),
                "request-two", obj("request_id", "request-two", "created_at", "2026-10-18T01:00:00Z", "phase", "completed"));
        EventJournal journal = new EventJournal(directory, "fixture-secret");
        JsonNode first = journal.page("customer-a", "conversation-main", "", 0, 2, jobs);
        check(first.path("total").asInt() == 6, "total excludes foreign conversation");
        check(first.path("items").size() == 2 && first.path("items").get(0).path("seq").asLong() == 1
                && first.path("items").get(1).path("seq").asLong() == 3, "page preserves customer sequence gaps");
        check(first.path("items").get(0).path("payload").path("text").asText().equals("中文正文🙂"), "UTF-8 survives blank lines");
        check(first.path("next_after_seq").asLong() == 3 && first.path("has_more").asBoolean(), "first cursor and has_more");
        check(first.path("history_available_from").asText().equals(AT), "history starts at first conversation event");
        check(first.path("requests").size() == 4, "manual operations and existing jobs have one summary each");
        check(summary(first, "request-one").path("event_count").asInt() == 3
                && summary(first, "request-one").path("through_seq").asInt() == 12, "job metadata and scoped count retained");
        check(summary(first, "manual-failed").path("phase").asText().equals("failed")
                && summary(first, "manual-success").path("phase").asText().equals("completed"), "manual operation summary phases");
        check(summary(first, "manual-success").path("event_count").asInt() == 1, "manual summary event count");
        JsonNode second = journal.page("customer-a", "conversation-main", "", 3, 2, jobs);
        check(second.path("items").get(0).path("seq").asInt() == 4
                && second.path("next_after_seq").asInt() == 5 && second.path("has_more").asBoolean(), "second page cursor");
        JsonNode last = journal.page("customer-a", "conversation-main", "", 5, 2, jobs);
        check(last.path("items").size() == 2 && last.path("next_after_seq").asInt() == 7
                && !last.path("has_more").asBoolean() && last.path("total").asInt() == 6, "last page keeps full total");
        JsonNode empty = journal.page("customer-a", "conversation-main", "", 999, 2, jobs);
        check(empty.path("items").isEmpty() && empty.path("next_after_seq").asLong() == 999
                && !empty.path("has_more").asBoolean(), "empty page keeps requested cursor");
        JsonNode request = journal.page("customer-a", "conversation-main", "request-one", 1, 1, jobs);
        check(request.path("total").asInt() == 3 && request.path("items").get(0).path("seq").asInt() == 5
                && request.path("has_more").asBoolean(), "request filter and cursor are independent");
        check(journal.page("customer-missing", "conversation-main", "", 0, 5, obj()).path("items").isEmpty(), "missing customer returns empty page");
        check(journal.page("customer-b", "conversation-main", "request-one", 0, 5, obj()).path("items").size() == 1, "customer isolation");
        check(journal.hasDiseaseOperation("customer-a", "conversation-main", "manual-failed")
                && journal.hasDiseaseOperation("customer-a", "conversation-main", "manual-success"), "both disease operation outcomes are indexed");
        check(!journal.hasDiseaseOperation("customer-a", "conversation-other", "manual-success")
                && !journal.hasDiseaseOperation("customer-missing", "conversation-main", "manual-success"), "disease scope isolation");
        check(journal.latestDiseaseOperation("customer-a", "conversation-main").equals("manual-success")
                && journal.latestDiseaseOperation("customer-a", "conversation-other").isEmpty(), "latest disease operation follows journal order");
        AtomicInteger count = new AtomicInteger();
        journal.forEachRequestEvent("customer-a", "conversation-main", "request-one", event -> {
            check(!event.path("id").asText().equals("foreign") && event.path("seq").asInt() != 2, "stream scope isolation");
            count.incrementAndGet();
            event.withObject("payload").put("text", "caller mutation");
        });
        check(count.get() == 3, "stream visits exact request only");
        check(journal.page("customer-a", "conversation-main", "request-one", 0, 1, jobs)
                .path("items").get(0).path("payload").path("text").asText().equals("中文正文🙂"), "consumer mutation cannot alter stored events");
        check(Arrays.equals(before, digest(file)), "startup, pages and callbacks preserve original bytes");
        EventJournal restarted = new EventJournal(directory, "fixture-secret");
        AtomicInteger observed = new AtomicInteger();
        restarted.observe(event -> observed.incrementAndGet());
        restarted.python("customer-a", "conversation-other", "another-request", "old-python-id", AT, "TEXT", "fixture", obj("text", "duplicate"));
        check(Arrays.equals(before, digest(file)) && observed.get() == 0, "restart dedup checks historical IDs across customer request scopes");
        restarted.python("customer-a", "conversation-main", "request-one", "new-python-id", AT, "TEXT", "fixture", obj("text", "fixture-secret"));
        check(observed.get() == 1, "new event notifies observer once");
        EventJournal appended = new EventJournal(directory, "fixture-secret");
        ObjectNode newest = appended.host("customer-a", "conversation-main", "request-one", "TEXT", obj("text", "new host event"));
        check(newest.path("seq").asLong() == 9, "append resumes customer sequence after restart and blank lines");
        check(appended.page("customer-a", "conversation-main", "request-one", 7, 5, jobs)
                .path("items").get(0).path("payload").path("text").asText().equals("[REDACTED]"), "disk append still redacts secrets");
    }

    private static void largeHistory(Path directory) throws Exception {
        Files.createDirectories(directory);
        Path file = directory.resolve("large-customer.jsonl");
        String body = "x".repeat(4096) + "中文🙂";
        try (var writer = Files.newBufferedWriter(file, StandardCharsets.UTF_8)) {
            for (int seq = 1; seq <= LARGE_ROWS; seq++)
                write(writer, row(seq, "large-customer", "large-conversation", "large-request",
                        "large-id-" + seq, "TEXT", body));
        }
        check(Files.size(file) > 120_000_000, "fixture exceeds the recommended 64 MiB heap");
        byte[] before = digest(file);
        EventJournal journal = new EventJournal(directory, "fixture-secret");
        JsonNode page = journal.page("large-customer", "large-conversation", "large-request", LARGE_ROWS - 4, 3, obj());
        check(page.path("total").asInt() == LARGE_ROWS && page.path("items").size() == 3
                && page.path("next_after_seq").asInt() == LARGE_ROWS - 1 && page.path("has_more").asBoolean(), "large file tail page and total");
        AtomicLong count = new AtomicLong();
        journal.forEachRequestEvent("large-customer", "large-conversation", "large-request", event -> {
            check(event.path("payload").path("text").asText().equals(body), "large stream preserves payload");
            check(event.path("seq").asLong() == count.incrementAndGet(), "large stream stays ordered");
        });
        check(count.get() == LARGE_ROWS, "large request stream does not truncate old events");
        EventJournal restarted = new EventJournal(directory, "fixture-secret");
        restarted.python("large-customer", "large-conversation", "large-request", "large-id-1", AT, "TEXT", "fixture", obj());
        check(Arrays.equals(before, digest(file)), "oldest event dedup and large history queries preserve bytes");
        ObjectNode appended = restarted.host("large-customer", "large-conversation", "large-request", "TEXT", obj());
        check(appended.path("seq").asInt() == LARGE_ROWS + 1, "large journal resumes sequence after restart");
        System.out.println("Large history: " + Files.size(file) + " bytes, " + LARGE_ROWS
                + " rows, JVM max heap " + Runtime.getRuntime().maxMemory() + " bytes");
    }

    private static void rejectedHistory(Path root) throws Exception {
        String good = row(1, "invalid-customer", "conversation", "request", "one", "TEXT", "正文").toString();
        String[] invalid = {
                good + "\n{broken-json\n",
                good + "\n" + row(3, "invalid-customer", "conversation", "request", "three", "TEXT", "正文") + "\n",
                good + "\n" + row(2, "wrong-customer", "conversation", "request", "two", "TEXT", "正文") + "\n"
        };
        for (int index = 0; index < invalid.length; index++) {
            Path directory = Files.createDirectories(root.resolve("invalid-" + index));
            Path file = directory.resolve("invalid-customer.jsonl");
            Files.writeString(file, invalid[index], StandardCharsets.UTF_8);
            byte[] before = digest(file);
            try {
                new EventJournal(directory, "fixture-secret");
                throw new AssertionError("invalid journal accepted, case " + index);
            } catch (IOException expected) {
                check(Arrays.equals(before, digest(file)), "rejected journal remains intact, case " + index);
            }
        }
    }

    public static void main(String[] args) throws Exception {
        Path root = Files.createTempDirectory("event-journal-disk-check-");
        try {
            smallContracts(root.resolve("small"));
            rejectedHistory(root);
            largeHistory(root.resolve("large"));
            System.out.println("EventJournalDiskContractCheck passed: bounded-memory startup, disk pages/stream, UTF-8, isolation, summaries, restart sequence, historical dedup, read-only queries and invalid-log rejection.");
        } finally {
            try (var files = Files.walk(root)) {
                for (Path file : files.sorted(Comparator.reverseOrder()).toList()) Files.deleteIfExists(file);
            }
        }
    }
}
