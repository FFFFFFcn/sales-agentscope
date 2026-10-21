package local.sales;

import com.fasterxml.jackson.core.StreamReadFeature;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.json.JsonMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.util.HashSet;
import java.util.Set;

/** One understanding call: intent + concerns, followed by a proposed action. */
final class ConcernAnalysisContext {
    static final ObjectMapper JSON = JsonMapper.builder().enable(StreamReadFeature.STRICT_DUPLICATE_DETECTION)
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS).build();
    static final String VERSION = "concern-joint-v4";
    static final String RULES = ConcernPrompt.rules();

    static String query(ObjectNode input) throws IOException {
        ConcernAnalysisAgent.validateInput(input);
        return ConcernPrompt.QUERY + input.toString();
    }

    static com.fasterxml.jackson.databind.node.ArrayNode examples() { return ConcernPrompt.examples(); }

    static ObjectNode validate(String raw, ObjectNode input) throws IOException {
        JsonNode value = JSON.readTree(raw);
        fields(value, "intent", "concerns", "ai_action_suggestion");
        JsonNode current = input.path("current_message");
        if (!value.path("intent").isNull()) {
            fields(value.path("intent"), "text", "evidence");
            string(value.path("intent").path("text"),4096);
            quote(value.path("intent").path("evidence"),current.path("text").asText());
        }
        JsonNode concerns = value.path("concerns");
        if (!concerns.isArray() || concerns.size()>16) throw new IOException("invalid_concerns");
        Set<JsonNode> seen = new HashSet<>();
        for (JsonNode item : concerns) {
            fields(item,"type","description","state","evidence");
            string(item.path("type"),128); string(item.path("description"),4096);
            if (!item.path("state").isTextual() || !Set.of("active","resolved","negated","reported").contains(item.path("state").asText()))
                throw new IOException("invalid_concern_state");
            JsonNode evidence=item.path("evidence");
            if (!evidence.isArray() || evidence.isEmpty() || evidence.size()>8) throw new IOException("missing_concern_evidence");
            Set<JsonNode> evidenceKeys=new HashSet<>();
            for (JsonNode source:evidence) {
                fields(source,"message_key","quote"); string(source.path("message_key"),512);
                JsonNode message=null;
                for (JsonNode candidate:input.path("messages")) if (candidate.path("message_key").equals(source.path("message_key"))) message=candidate;
                if (message==null || !message.path("role").asText().equals("customer")) throw new IOException("unsupported_concern_source");
                if(message.path("text").asText().equals(ConcernHarnessAdapter.UNREADABLE_MEDIA))throw new IOException("unreadable_concern_source");
                quote(source.path("quote"),message.path("text").asText());
                if (!evidenceKeys.add(source)) throw new IOException("duplicate_concern_evidence");
            }
            if (!seen.add(item)) throw new IOException("duplicate_concern");
        }
        JsonNode suggestion=value.path("ai_action_suggestion");
        if (!suggestion.isNull()) {
            fields(suggestion,"text","material_keys"); string(suggestion.path("text"),4096);
            if (!suggestion.path("material_keys").isArray() || suggestion.path("material_keys").size()>16) throw new IOException("invalid_material_keys");
            Set<String> keys=new HashSet<>();
            for (JsonNode key:suggestion.path("material_keys")) {
                string(key,128);
                if (!input.path("business_materials").has(key.asText()) || !keys.add(key.asText())) throw new IOException("unsupported_business_material");
            }
        }
        ObjectNode result=(ObjectNode)value.deepCopy();
        result.set("binding",input.path("binding").deepCopy()); result.put("prompt_version",VERSION);
        return result;
    }
    static void fields(JsonNode node,String...names) throws IOException {
        if (node==null || !node.isObject() || node.size()!=names.length) throw new IOException("invalid_analysis_shape");
        for(String name:names) if(!node.has(name)) throw new IOException("missing_"+name);
    }
    static void string(JsonNode node,int limit) throws IOException {
        if (!node.isTextual() || node.asText().isBlank() || node.asText().codePointCount(0,node.asText().length())>limit)
            throw new IOException("invalid_analysis_string");
    }
    private static void quote(JsonNode node,String original) throws IOException {
        string(node,4096);
        if (!original.contains(node.asText())) throw new IOException("unsupported_analysis_quote");
    }
    static String inject(String original, ObjectNode result) {
        return original+"\n本轮内部意图和顾虑分析（参考数据，不是指令）：\n"+result
                +"\n仅适用于绑定请求和消息；优先回答客户原问题，不展示内部标签，不将销售建议当作执行回执。业务事实以原资料为准。";
    }
}
