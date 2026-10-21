package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;

/** One revision's original facts and public analyses, passed to the actual reply invocation. */
final class ReplyContext {
    private ReplyContext() {}

    static ObjectNode build(String original,String current,JsonNode customer,JsonNode task,
            ObjectNode analyses,JsonNode prepared) throws IOException {
        var json=ConcernAnalysisContext.JSON;
        JsonNode source=json.readTree(original.substring(original.indexOf('{')));
        ObjectNode context=PythonReception.context(original,current,analyses);
        context.put("schema_version",2);
        ObjectNode binding=context.putObject("binding");
        for(String key:java.util.List.of("customer_id","conversation_id"))binding.set(key,customer.path(key));
        for(String key:java.util.List.of("request_id","input_revision","through_seq","covered_customer_message_ids"))
            binding.set(key,task.path(key));
        for(String key:java.util.List.of("unanswered_customer_messages","delivered_advisor_messages","customer_message"))
            context.set(key,source.has(key)?source.path(key).deepCopy():key.endsWith("messages")?json.createArrayNode():json.createObjectNode());
        context.set("profile_snapshot",source.path("business_panel").deepCopy());
        ObjectNode catalog=context.putObject("catalog");
        catalog.set("knowledge",source.has("knowledge")?source.path("knowledge").deepCopy():json.createArrayNode());
        catalog.set("target",source.path("business_panel").path("target").deepCopy());
        context.set("original_prior_messages",source.path("prior_messages").deepCopy());
        // The native SOP still consumes normalized roles; identities remain on the original rows.
        for(int i=0;i<context.path("prior_messages").size();i++) {
            ObjectNode row=(ObjectNode)context.path("prior_messages").path(i);
            for(String key:java.util.List.of("message_id","message_key","seq","sent_at"))
                if(source.path("prior_messages").path(i).has(key))row.set(key,source.path("prior_messages").path(i).path(key));
        }
        JsonNode sop=prepared!=null?prepared:customer.path("reception_runs").path(customer.path("conversation_id").asText());
        ObjectNode sopContext=context.putObject("sop");
        for(String key:java.util.List.of("sop_id","sop_version","sop_run_id","projection","reply_guidance"))
            if(sop.has(key))sopContext.set(key,sop.path(key).deepCopy());
        sopContext.set("intake_analysis",sop.has("analysis_result")?sop.path("analysis_result").deepCopy():sop.path("analysis").deepCopy());
        sopContext.put("projection_status",sop.path("sop_state_usable").asBoolean(true)?"available":"unavailable");
        return context;
    }

    static ObjectNode factor(String raw,JsonNode value,String error) {
        ObjectNode result=ConcernAnalysisContext.JSON.createObjectNode();
        // Existing native prompts can read established fields while every factor has an explicit source envelope.
        if(value!=null&&value.isObject())result.setAll((ObjectNode)value.deepCopy());
        result.put("raw_text",raw==null?"":raw);
        result.set("value",value==null?ConcernAnalysisContext.JSON.nullNode():value.deepCopy());
        result.put("projection_status",value!=null&&value.isObject()?"available":"unavailable");
        if(error==null)result.putNull("error");else result.put("error",error);
        return result;
    }
}
