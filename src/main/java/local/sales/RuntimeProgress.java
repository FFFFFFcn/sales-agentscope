package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.List;

/** Immutable display projection. Reads never take the business or state monitor. */
final class RuntimeProgress {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static ObjectNode select(JsonNode source,String... fields) {
        ObjectNode result=JSON.createObjectNode();
        for(String field:fields)if(source.has(field))result.set(field,source.path(field).deepCopy());
        return result;
    }
    static ObjectNode snapshot(ObjectNode customer) {
        ObjectNode copy=select(customer,"scope","customer_id","conversation_id","customer_profile_id","enterprise_id",
                "account_id","control_version","business_control_version","last_message_seq","last_job","reception_mode","business_reception_mode",
                "input_revision","reply_workflow_version","analysis_workflow_version","panel_suggested_through_seq","customer_answered_through_seq");
        ObjectNode jobs=copy.putObject("jobs");
        for(JsonNode task:customer.path("jobs")) {
            String request=task.path("request_id").asText();
            jobs.set(request,select(task,"request_id","created_at","completed_at","phase","through_seq","reply_workflow_version","analysis_workflow_version","input_revision"));
        }
        String request=customer.path("last_job").asText();
        JsonNode task=customer.path("jobs").path(request);
        ObjectNode binding=select(task.path("analysis_binding"),"customer_id","conversation_id","profile_id","enterprise_id","account_id",
                "scope_key","request_id","through_message_key","through_message_seq","control_version","business_control_version","analysis_revision","target_id",
                "reply_workflow_version","input_revision");
        // Before the analysis snapshot, only lifecycle observations are available.
        if(binding.isEmpty()) {
            binding=select(customer,"customer_id","conversation_id","enterprise_id","account_id","control_version","business_control_version");
            binding.set("profile_id",customer.path("customer_profile_id"));binding.set("request_id",task.path("request_id"));
            binding.set("through_message_seq",task.path("through_seq"));
        }
        for(String field:List.of("reply_workflow_version","input_revision"))
            if(task.has(field))binding.set(field,task.path(field).deepCopy());
        if(task.path("analysis_workflow_version").asText().equals("full-sales-analysis-v7-reply-context"))
            binding.put("reply_workflow_version","reply-execution-v1");
        ObjectNode current=select(binding,"customer_id","conversation_id","profile_id","control_version","target_id","analysis_revision");
        current.set("last_message_seq",customer.path("last_message_seq"));
        JsonNode target=task.path("analysis_score_snapshot").path("target");
        if(!target.isObject())target=task.path("analysis_binding").path("target");
        if(target.isObject()) {
            current.set("target_id",target.path("repurchase_target_id"));
            current.put("target_hash",RoundScoreAgent.hash(RoundScoreAgent.canonical(target)));
        }
        JsonNode saved=task.path("analysis_writeback_receipt");
        if(saved.path("persistence_status").asText().equals("saved")&&saved.path("upstream_receipt").has("analysis_revision"))
            current.set("analysis_revision",saved.path("upstream_receipt").path("analysis_revision"));
        copy.set("runtime_binding",binding);copy.set("runtime_current",current);
        copy.set("working_summary",WorkSummary.project(customer,current));
        copy.set("runtime_task",select(task,"request_id","phase","through_seq","auto_delivery_allowed","sync_receipt","analysis_binding",
                "analysis_writeback_receipt","reply_workflow_version","analysis_workflow_version","input_revision","reply_text","covered_customer_message_ids","reason_code"));
        for(String marker:List.of("reception_prepare_input","reception_input","reception_prepare_result","reception_result"))
            if(task.has(marker))((ObjectNode)copy.path("runtime_task")).put(marker,true);
        return copy;
    }
    static ObjectNode project(ObjectNode snapshot,List<? extends JsonNode> events) {
        return project(snapshot,WorkSummary.eventSource(events));
    }
    static ObjectNode project(ObjectNode snapshot,WorkSummary.EventSource events) {
        JsonNode binding=snapshot.path("runtime_binding"),task=snapshot.path("runtime_task");
        if(!binding.hasNonNull("request_id")||!binding.path("through_message_seq").isIntegralNumber())return null;
        ObjectNode result=JSON.createObjectNode();
        result.set("binding",binding.deepCopy());result.set("phase",task.path("phase"));
        for(String field:List.of("reply_workflow_version","input_revision","reply_text","covered_customer_message_ids"))
            if(task.has(field))result.set(field,task.path(field).deepCopy());
        long[] revision={0};
        boolean[] hasEvents={false};
        result.set("runtime_steps",WorkSummary.runtimeSteps(snapshot,task,binding,snapshot.path("runtime_current"),consumer ->
                events.forEach(row -> {
                    long sequence=row.path("seq").asLong();
                    revision[0]=hasEvents[0]?Math.max(revision[0],sequence):sequence;
                    hasEvents[0]=true;consumer.accept(row);
                })));
        ObjectNode summary=snapshot.path("working_summary") instanceof ObjectNode value?value.deepCopy():null;
        if(summary!=null)summary.set("runtime_steps",result.path("runtime_steps"));
        result.set("working_summary",summary);
        result.put("revision",revision[0]);
        return result;
    }
}
