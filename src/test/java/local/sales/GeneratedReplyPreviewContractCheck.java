package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;

/** Generated answers belong to the sales panel until a formal message receipt exists. */
public final class GeneratedReplyPreviewContractCheck {
    private static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    private static void noCustomerDraft(ReplyExecutionContractCheck.Fixture f,String request,boolean formal)throws Exception {
        JsonNode page=f.call("GET","messages",null),status=f.call("GET","analysis/status",null);
        check(page.path("local_visible").isEmpty(),"generated answer never becomes a local customer bubble: "+request);
        check(status.path("sentence_stream").isNull()||status.path("sentence_stream").isMissingNode(),"customer receives no incremental draft: "+request);
        long count=0;
        for(JsonNode row:page.path("items")) {
            check(!row.path("source_kind").asText().equals("generated_reply_preview"),"customer history contains only formal source messages");
            if(row.path("role").asText().equals("ai")&&row.path("content").asText().equals(f.body(request)))count++;
        }
        check(count==(formal?1:0),"one formal result or zero unsent results: "+request+" / "+count);
    }
    public static void main(String[] args)throws Exception {
        try(ReplyExecutionContractCheck.Fixture f=new ReplyExecutionContractCheck.Fixture()) {
            var field=HarnessServer.class.getDeclaredField("listeners");field.setAccessible(true);
            @SuppressWarnings("unchecked") var listeners=(java.util.List<BlockingQueue<String>>)field.get(f.app);
            BlockingQueue<String> wire=new LinkedBlockingQueue<>();listeners.add(wire);
            f.holdAnalysis.set(true);f.send("pending","多少钱");
            check(f.analysisEntered.await(8,TimeUnit.SECONDS),"generated answer reaches independent persistence attempt");
            try {
                JsonNode task=f.customer().path("jobs").path("pending");
                check(task.path("reply_text").asText().equals(f.body("pending"))&&task.path("generated_reply").path("text").asText().equals(f.body("pending")),"complete sales suggestion is durable before analysis save finishes");
                check(!task.has("sync_receipt")&&f.aiSends.get()==0,"sales suggestion has no fabricated customer delivery");
                var preview=HarnessServer.class.getDeclaredMethod("replyDraftSnapshot",ObjectNode.class,JsonNode.class);preview.setAccessible(true);
                check(preview.invoke(f.app,(ObjectNode)f.customer(),task)==null,"new workflow has no customer preview projection");
                check(wire.stream().anyMatch(packet->packet.contains("activity")&&packet.contains("reply")),"sales update signal exists before persistence completes");
            }finally {f.releaseAnalysis.countDown();listeners.remove(wire);}
            f.sent(f.done("pending"),"pending");noCustomerDraft(f,"pending",true);

            f.rejectSend.set(503);f.send("unsent","多少钱");JsonNode failed=f.done("unsent");
            check(failed.path("phase").asText().equals("failed")&&failed.path("reply_text").asText().equals(f.body("unsent")),"real send failure keeps original sales text and failed outcome");
            noCustomerDraft(f,"unsent",false);
            int replies=f.replyCalls.get(),sends=f.aiSends.get(),posts=f.analysisPosts.get();
            f.reopen();
            for(int i=0;i<3;i++)noCustomerDraft(f,"unsent",false);
            check(f.replyCalls.get()==replies&&f.aiSends.get()==sends&&f.analysisPosts.get()==posts,"restart and repeated reads never replay the old draft");

            f.rejectSend.set(0);f.rejectAnalysis.set(422);f.send("save-failed","多少钱");JsonNode saved=f.done("save-failed");f.sent(saved,"save-failed");
            check(saved.path("analysis_persistence_status").asText().equals("failed"),"analysis persistence remains truthfully failed after customer delivery");
            for(int i=0;i<3;i++)noCustomerDraft(f,"save-failed",true);
            f.mode("HUMAN");f.send("human-panel","多少钱");JsonNode suggestion=f.done("human-panel");
            check(suggestion.path("phase").asText().equals("suggested")&&f.call("GET","analysis/status",null).path("generated_reply").path("text").asText().equals(f.body("human-panel")),"HUMAN publishes complete current sales suggestion");
            noCustomerDraft(f,"human-panel",false);f.healthy();
        }
        System.out.println("GeneratedReplyPreviewContractCheck passed: sales-only durable generation and update signal before persistence, formal-only customer history, actual send/save failures, restart/read idempotency and HUMAN suggestions.");
    }
}
