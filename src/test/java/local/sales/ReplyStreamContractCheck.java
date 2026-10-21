package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import io.agentscope.core.event.TextBlockDeltaEvent;
import io.agentscope.core.event.ThinkingBlockDeltaEvent;
import java.util.List;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;

/** Intermediate model output stays internal; customer history contains only formal complete messages. */
public final class ReplyStreamContractCheck {
    private static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    public static void main(String[] args)throws Exception {
        ReplyDraft internal=new ReplyDraft(new ObjectMapper().createObjectNode().put("request_id","internal-only"));
        check(!internal.accept(new ThinkingBlockDeltaEvent("reply","thinking","private reasoning")),"thinking is never public model text");
        check(!internal.accept(new TextBlockDeltaEvent("reply","text","child text").withSource("child")),"child output is not the public reply");
        check(internal.accept(new TextBlockDeltaEvent("reply","text","内部增量")),"diagnostics may retain root public text internally");
        try(ReplyExecutionContractCheck.Fixture f=new ReplyExecutionContractCheck.Fixture()) {
            var field=HarnessServer.class.getDeclaredField("listeners");field.setAccessible(true);
            @SuppressWarnings("unchecked") var listeners=(List<BlockingQueue<String>>)field.get(f.app);
            BlockingQueue<String> wire=new LinkedBlockingQueue<>();listeners.add(wire);
            f.blockReply("stream");f.send("stream","多少钱");f.awaitReply();
            try {
                JsonNode status=f.call("GET","analysis/status",null),messages=f.call("GET","messages",null);
                check(status.path("sentence_stream").isNull()||status.path("sentence_stream").isMissingNode(),"active model never creates customer sentence stream");
                check(messages.path("local_visible").isEmpty()&&f.officialAiTexts().isEmpty(),"generation creates neither customer preview nor formal message");
                check(wire.stream().noneMatch(packet->packet.contains("event: chatflow")||packet.contains("private reasoning")||packet.contains("内部增量")),"SSE carries no intermediate customer chat content");
            }finally {f.releaseReply();listeners.remove(wire);}
            f.sent(f.done("stream"),"stream");
            JsonNode formal=f.call("GET","messages",null);
            check(formal.path("local_visible").isEmpty()&&f.officialAiTexts().size()==1&&f.officialAiTexts().get(0).asText().equals(f.body("stream")),"only the complete formally sent reply appears once");
            f.emptyReply.set(true);f.send("empty-stream","继续");check(f.done("empty-stream").path("phase").asText().equals("failed"),"no public reply is an actual failed generation");
            check(f.officialAiTexts().size()==1,"empty model result does not append a fallback customer bubble");f.healthy();
        }
        check(HarnessServer.REPLY_MODEL.equals("deepseek:deepseek-v4-pro"),"reply model choice remains unchanged");
        System.out.println("ReplyStreamContractCheck passed: internal thinking/child isolation, no customer deltas or previews, exactly one complete formal reply, no empty-output fallback, and model configuration.");
    }
}
