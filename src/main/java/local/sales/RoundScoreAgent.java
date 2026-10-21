package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import io.agentscope.core.agent.RuntimeContext;
import io.agentscope.core.message.UserMessage;
import io.agentscope.harness.agent.HarnessAgent;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Duration;
import java.util.HexFormat;
import java.util.TreeMap;

/** One semantic call; the original task owns its durable invocation and result journal. */
final class RoundScoreAgent {
    @FunctionalInterface interface Runner { String run(ObjectNode input) throws Exception; }
    private final Runner runner;
    RoundScoreAgent(Runner runner) { this.runner = runner; }
    static RoundScoreAgent harness(Path root, String model) throws IOException {
        Path workspace = root.resolve("round-score-workspace"); Files.createDirectories(workspace);
        return new RoundScoreAgent(input -> {
            JsonNode b = input.path("binding");
            String user = hash(b.path("scope").asText() + "|" + b.path("customer_id").asText());
            String session = hash(user + "|" + b.path("original_request_id").asText() + "|" + input.path("input_hash").asText());
            try (HarnessAgent agent = HarnessAgent.builder().name("round-score-analyst").agentId("round-score-analyst")
                    .sysPrompt(RoundScoreContext.RULES).model(HarnessModels.resolve(model)).modelResolver(HarnessModels::resolve).workspace(workspace).build()) {
                var result = agent.call(new UserMessage(input.toString()), RuntimeContext.builder()
                        .userId("round-score-" + user).sessionId("round-score-" + session).build()).block(Duration.ofMinutes(2));
                if (result == null) throw new IOException("empty_round_score_reply");
                return result.getTextContent();
            }
        });
    }
    String run(ObjectNode input) throws Exception { return runner.run(input.deepCopy()); }
    static String canonical(JsonNode value) {
        if (value.isObject()) {
            var sorted = new TreeMap<String, JsonNode>(); value.fields().forEachRemaining(e -> sorted.put(e.getKey(), e.getValue()));
            var parts = new java.util.ArrayList<String>();
            ObjectMapper json = new ObjectMapper();
            sorted.forEach((k,v) -> parts.add(json.getNodeFactory().textNode(k).toString() + ":" + canonical(v)));
            return "{" + String.join(",", parts) + "}";
        }
        if (value.isArray()) {
            var parts = new java.util.ArrayList<String>(); value.forEach(v -> parts.add(canonical(v)));
            return "[" + String.join(",", parts) + "]";
        }
        if (value.isNumber()) return value.decimalValue().stripTrailingZeros().toPlainString();
        return value.toString();
    }
    static String hash(String value) {
        try { return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8))); }
        catch (java.security.NoSuchAlgorithmException impossible) { throw new IllegalStateException(impossible); }
    }
}
