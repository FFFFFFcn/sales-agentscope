package local.sales;

import com.fasterxml.jackson.databind.node.ObjectNode;
import io.agentscope.core.event.AgentEvent;
import io.agentscope.core.event.AgentResultEvent;
import io.agentscope.core.event.TextBlockDeltaEvent;

/** Ephemeral whole-reply preview. Only the root agent's public text enters this stream. */
final class ReplyDraft {
    final ObjectNode binding;
    private String replyId = "", text = "", state = "streaming";
    private long revision, lastPublished;
    ReplyDraft(ObjectNode binding) { this.binding = binding.deepCopy(); }
    boolean accept(AgentEvent event) {
        if (event.getSource() != null) return false;
        if (event instanceof TextBlockDeltaEvent delta) {
            if (delta.getDelta() == null || delta.getDelta().isEmpty()) return false;
            if (!replyId.equals(delta.getReplyId())) { replyId = delta.getReplyId(); text = ""; }
            text += delta.getDelta();
        } else if (event instanceof AgentResultEvent result && result.getResult() != null) {
            text = result.getResult().getTextContent();
            if (text == null) text = "";
        } else return false;
        revision++;
        return true;
    }
    boolean shouldPublish(AgentEvent event) {
        long now = System.nanoTime();
        if (lastPublished != 0 && now - lastPublished < 50_000_000 && !(event instanceof AgentResultEvent)) return false;
        lastPublished = now; return true;
    }
    ObjectNode snapshot() {
        ObjectNode value = binding.deepCopy();
        value.put("state", state).put("draft_text", text).put("delivered_count", 0)
                .put("streaming_delivery", true).put("stream_revision", revision);
        return value;
    }
    boolean active() { return state.equals("streaming"); }
    void complete() { state = "complete"; }
    ObjectNode progress(String state) {
        ObjectNode value = snapshot();
        value.put("event", state.equals("streaming") ? "answer_chunk" : "sentence_stream_finished")
                .put("full_text", text).put("state", state);
        return value;
    }
}
