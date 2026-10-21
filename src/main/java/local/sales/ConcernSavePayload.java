package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

/** Full API transport assembled from an existing snapshot; only three fields are replaced. */
final class ConcernSavePayload {
    static final String[] PRESERVED={"current_round_score","customer_states","recommended_script","emotion_score","purchase_intent_score","predicted_repurchase_rate"};
    static ObjectNode fields(JsonNode result) throws IOException {
        ObjectNode patch=ConcernAnalysisContext.JSON.createObjectNode();
        List<String> types=new ArrayList<>(),descriptions=new ArrayList<>(),quotes=new ArrayList<>();
        for(JsonNode item:result.path("concerns"))if(item.path("state").asText().equals("active")) {
            types.add(item.path("type").asText());descriptions.add(item.path("description").asText());
            for(JsonNode source:item.path("evidence"))if(!quotes.contains(source.path("quote").asText()))quotes.add(source.path("quote").asText());
        }
        if(descriptions.isEmpty())patch.putNull("concern");
        else {
            ObjectNode concern=patch.putObject("concern");
            concern.put("type",types.size()==1?types.get(0):"多个顾虑").put("description",String.join("\n",descriptions)).put("evidence",String.join("\n",quotes));
            ConcernAnalysisContext.string(concern.path("type"),128);ConcernAnalysisContext.string(concern.path("description"),4096);ConcernAnalysisContext.string(concern.path("evidence"),4096);
        }
        for(String field:new String[]{"intent","ai_action_suggestion"}) {
            if(result.path(field).isNull())patch.putNull(field);
            else {ConcernAnalysisContext.string(result.path(field).path("text"),4096);patch.set(field,result.path(field).path("text").deepCopy());}
        }
        return patch;
    }
    static ObjectNode build(JsonNode snapshot,JsonNode result,String request,JsonNode calibration) throws IOException {
        ObjectNode payload=ConcernAnalysisContext.JSON.createObjectNode();payload.put("schema_version",1).put("request_id",request);
        if(!snapshot.path("sync_context").isObject())throw new IOException("missing_sales_sync_context");
        payload.set("context",snapshot.path("sync_context").deepCopy());
        payload.putObject("producer").put("type","AGENT").put("run_id",request).put("workflow_version",ConcernAnalysisContext.VERSION);
        ObjectNode stages=payload.putObject("stage_assessment");
        for(String key:new String[]{"initial_stage","current_stage"}) {
            if(!snapshot.has(key))throw new IOException("missing_saved_"+key);
            stages.set(key,snapshot.get(key).deepCopy());
        }
        stages.putNull("reason");
        ObjectNode analysis=payload.putObject("analysis");
        for(String key:PRESERVED){if(!snapshot.has(key))throw new IOException("missing_saved_"+key);analysis.set(key,snapshot.get(key).deepCopy());}
        if(!snapshot.path("predicted_repurchase_rate").isNull() && (calibration==null||!calibration.isObject()))throw new IOException("saved_probability_calibration_unavailable");
        analysis.set("calibration_metadata",calibration==null?ConcernAnalysisContext.JSON.nullNode():calibration.deepCopy());
        analysis.setAll(fields(result));return payload;
    }
}
