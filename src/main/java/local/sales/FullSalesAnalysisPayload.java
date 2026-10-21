package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.util.Set;

/** One current-round replacement. Customer-state extraction is a deferred feature. */
final class FullSalesAnalysisPayload {
    static final String VERSION = "parallel-sales-analysis-v1";
    static final String[] READBACK_FIELDS = {"current_round_score", "customer_states", "concern", "intent",
            "ai_action_suggestion", "recommended_script", "emotion_score", "purchase_intent_score", "predicted_repurchase_rate"};

    static ObjectNode build(JsonNode snapshot, JsonNode purchase, JsonNode concern, JsonNode roundScore,
                            String reply, String requestId) throws IOException {
        if (requestId == null || requestId.isBlank() || !snapshot.path("sync_context").isObject())
            throw new IOException("missing_full_sales_sync_context");
        if (!requestId.equals(purchase.path("request_id").asText()) || !purchase.has("purchase_intent_score"))
            throw new IOException("invalid_current_purchase_result");
        if (!concern.isObject() || !concern.has("concerns") || !concern.has("intent") || !concern.has("ai_action_suggestion"))
            throw new IOException("missing_current_concern_result");
        if (!roundScore.isObject() || !roundScore.has("current_round_score"))
            throw new IOException("missing_current_round_score_result");
        score(roundScore.path("current_round_score"), false);
        score(purchase.path("purchase_intent_score"), true);
        String initial = roundScore.path("initial_stage").asText(), current = roundScore.path("current_stage").asText();
        if (!Set.of("LV1", "LV2", "LV3", "LV4").contains(initial)
                || !Set.of("LV1", "LV2", "LV3", "LV4", "LV5").contains(current))
            throw new IOException("invalid_current_stage_result");
        ObjectNode payload = ConcernAnalysisContext.JSON.createObjectNode();
        payload.put("schema_version", 1).put("request_id", requestId);
        payload.set("context", snapshot.path("sync_context").deepCopy());
        payload.putObject("producer").put("type", "AGENT").put("run_id", requestId).put("workflow_version", VERSION);
        ObjectNode stages = payload.putObject("stage_assessment");
        stages.put("initial_stage", initial).put("current_stage", current);
        stages.put("reason", "本轮确定性计分结果：" + roundScore.path("current_round_score").asText() + "，阶段 " + current);
        ObjectNode analysis = payload.putObject("analysis");
        analysis.set("current_round_score", roundScore.path("current_round_score").deepCopy());
        analysis.putArray("customer_states");
        analysis.setAll(ConcernSavePayload.fields(concern));
        analysis.put("recommended_script", reply);
        analysis.putNull("emotion_score");
        analysis.set("purchase_intent_score", purchase.path("purchase_intent_score").deepCopy());
        analysis.putNull("predicted_repurchase_rate");
        analysis.putNull("calibration_metadata");
        return payload;
    }

    static void validateReply(String reply) throws IOException {
        if(reply==null||reply.isBlank())
            throw new IOException("invalid_current_reply_draft");
    }

    private static void score(JsonNode value, boolean nullable) throws IOException {
        if (nullable && value.isNull()) return;
        if (!value.isNumber() || !Double.isFinite(value.asDouble()) || value.asDouble() < 0 || value.asDouble() > 100)
            throw new IOException("invalid_current_analysis_score");
    }

    static boolean sameValue(JsonNode expected, JsonNode actual) {
        if (expected.isNumber() && actual.isNumber()) return expected.decimalValue().compareTo(actual.decimalValue()) == 0;
        if(expected.isObject() && actual.isObject()) {
            if(expected.size()!=actual.size())return false;
            var fields=expected.fields();
            while(fields.hasNext()){var field=fields.next();if(!sameValue(field.getValue(),actual.path(field.getKey())))return false;}
            return true;
        }
        if(expected.isArray() && actual.isArray()) {
            if(expected.size()!=actual.size())return false;
            for(int i=0;i<expected.size();i++)if(!sameValue(expected.get(i),actual.get(i)))return false;
            return true;
        }
        return expected.equals(actual);
    }
}
