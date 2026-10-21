package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;

/** Converts an original Harness context without replacing history or using analysis as facts. */
final class ConcernHarnessAdapter {
    static final String UNREADABLE_MEDIA = "[媒体消息：内容不可读取]";
    static ObjectNode input(String owner,String conversation,String request,String current,JsonNode source,JsonNode task,JsonNode customer) throws IOException {
        return input(owner,conversation,request,current,source,task,customer,task.path("analysis_binding"));
    }
    static ObjectNode input(String owner,String conversation,String request,String current,JsonNode source,JsonNode task,JsonNode customer,JsonNode requestBinding) throws IOException {
        var json=ConcernAnalysisContext.JSON;
        ObjectNode input=json.createObjectNode();
        ObjectNode binding=input.putObject("binding");
        binding.put("scope",owner).put("customer_id",customer.path("customer_id").asText())
                .put("profile_id",owner.startsWith("business-")?requestBinding.path("profile_id").asText():"local-profile")
                .put("conversation_id",conversation).put("request_id",request)
                .put("message_key",requestBinding.path("through_message_key").asText())
                .put("seq",task.path("through_seq").asLong())
                .put("profile_version",requestBinding.path("profile_version").asLong(0));
        ArrayNode messages=input.putArray("messages");
        if(!source.path("prior_messages").isArray())throw new IOException("invalid_concern_history");
        for(JsonNode prior:source.path("prior_messages")) {
            String role=prior.path("role").asText();
            if(role.equals("ai")||role.equals("human"))role="assistant";
            if(role.equals("user"))role="customer";
            if(!role.equals("customer")&&!role.equals("assistant"))throw new IOException("unsupported_concern_history_role");
            String key=prior.path("message_key").asText(prior.path("message_id").asText());
            String text=prior.path("text").asText(prior.path("content").asText());
            if(text.isBlank() && prior.path("message_type").isIntegralNumber()
                    && prior.path("message_type").asInt()>=2 && prior.path("message_type").asInt()<=5
                    && !prior.path("resource_id").asText("").isBlank())text=UNREADABLE_MEDIA;
            if(key.isBlank()||text.isBlank())throw new IOException("incomplete_concern_history");
            if(!prior.path("seq").isIntegralNumber()||!prior.path("seq").canConvertToLong())throw new IOException("invalid_concern_history_seq");
            messages.addObject().put("message_key",key).put("seq",prior.path("seq").asLong()).put("role",role).put("text",text);
        }
        ObjectNode currentMessage=messages.addObject().put("message_key",binding.path("message_key").asText()).put("seq",binding.path("seq").asLong())
                .put("role","customer").put("text",current);
        input.set("current_message",currentMessage.deepCopy());
        ObjectNode materials=input.putObject("business_materials");
        if(source.path("knowledge").isArray()) {
            int index=0;for(JsonNode item:source.path("knowledge"))materials.put("knowledge-"+(++index),item.toString());
        }
        // Target product facts are contained in the existing target object, not dynamics or profile analyses.
        JsonNode target=source.path("business_panel").path("target");
        if(target.isObject()&&!target.isEmpty())materials.put("target-context",target.toString());
        JsonNode products=target.path("products");
        if(products.isArray()&&!products.isEmpty())materials.put("target-products",products.toString());
        ConcernAnalysisAgent.validateInput(input);return input;
    }
}
