package local.sales;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpServer;
import io.agentscope.core.message.UserMessage;
import io.agentscope.core.model.GenerateOptions;
import io.agentscope.core.model.ModelCreationContext;
import io.agentscope.core.model.ModelRegistry;
import java.net.InetSocketAddress;
import java.time.Duration;
import java.util.List;
import java.util.concurrent.atomic.AtomicReference;

/** Inspect the actual SDK HTTP body without calling a provider. */
public final class HarnessModelsContractCheck {
    public static void main(String[] args) throws Exception {
        var json = new ObjectMapper();
        var body = new AtomicReference<String>();
        var server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/", ex -> {
            body.set(new String(ex.getRequestBody().readAllBytes(), java.nio.charset.StandardCharsets.UTF_8));
            byte[] answer = "{\"id\":\"fixture\",\"object\":\"chat.completion\",\"created\":1,\"model\":\"fixture\",\"choices\":[{\"index\":0,\"message\":{\"role\":\"assistant\",\"content\":\"ok\"},\"finish_reason\":\"stop\"}],\"usage\":{\"prompt_tokens\":1,\"completion_tokens\":1,\"total_tokens\":2}}".getBytes();
            ex.getResponseHeaders().set("Content-Type", "application/json");
            ex.sendResponseHeaders(200, answer.length);
            ex.getResponseBody().write(answer); ex.close();
        });
        server.start();
        try {
            for (String purpose : List.of("reply", "general", "emotion", "purchase-intent", "basic-info", "concern")) {
                String id = purpose.equals("reply") ? HarnessServer.REPLY_MODEL : "deepseek:deepseek-flash";
                var configured = switch (purpose) {
                    case "basic-info" -> HarnessModels.resolveBasicInfo(id);
                    case "emotion" -> HarnessModels.resolveEmotion(id);
                    case "purchase-intent" -> HarnessModels.resolvePurchaseIntent(id);
                    case "concern" -> HarnessModels.resolveConcern(id);
                    default -> HarnessModels.resolve(id);
                };
                var field = configured.getClass().getDeclaredField("configuredOptions");
                field.setAccessible(true);
                var options = (GenerateOptions) field.get(configured);
                var model = ModelRegistry.resolve(id, ModelCreationContext.builder()
                        .apiKey("fixture-only").baseUrl("http://127.0.0.1:" + server.getAddress().getPort())
                        .stream(false).component(GenerateOptions.class, options).build());
                model.stream(List.of(new UserMessage("check")), List.of(), null).blockLast(Duration.ofSeconds(10));
                var request = json.readTree(body.get());
                if (!request.path("thinking").path("type").asText().equals("disabled")
                        || request.has("reasoning_effort")) throw new AssertionError(request.toString());
                if (purpose.equals("basic-info") || purpose.equals("emotion") || purpose.equals("purchase-intent") || purpose.equals("concern")) {
                    if (!request.path("temperature").isNumber()
                            || Math.abs(request.path("temperature").asDouble() - 0.1) > 0.000001)
                        throw new AssertionError(purpose + ": independent temperature missing: " + request);
                } else if (request.hasNonNull("temperature")) throw new AssertionError("general configuration changed: " + request);
                System.out.println(purpose + " " + id + ": outbound thinking.type=disabled; temperature=" + request.path("temperature"));
            }
        } finally { server.stop(0); }
    }
}
