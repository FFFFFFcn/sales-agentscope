package local.sales;

import com.fasterxml.jackson.databind.JsonNode;

/** Reply execution reports actual failures; auxiliary failures never become reply approval gates. */
public final class AutomaticSalesRetryContractCheck {
    private static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    private static void noRetry(JsonNode task) {
        check(!task.path("phase").asText().equals("review")&&task.path("automatic_retry_count").asInt()==0,"new workflow never waits for review or automatic business retries");
    }
    public static void main(String[] args)throws Exception {
        try(ReplyExecutionContractCheck.Fixture f=new ReplyExecutionContractCheck.Fixture()) {
            f.rejectAnalysis.set(503);int posts=f.analysisPosts.get();
            f.send("save-unavailable","多少钱");JsonNode task=f.done("save-unavailable");f.sent(task,"save-unavailable");noRetry(task);
            check(task.path("analysis_persistence_status").asText().equals("failed")&&f.analysisPosts.get()==posts+1&&f.replyCalls.get()==1&&f.aiSends.get()==1,"one failed auxiliary save still publishes one original answer");
            f.rejectAnalysis.set(0);f.invalidFactor.set("purchase_intent");
            f.send("raw-factor","多少钱");task=f.done("raw-factor");f.sent(task,"raw-factor");noRetry(task);
            check(f.replyCommands.get("raw-factor").path("context").path("analyses").path("purchase_intent").path("raw_text").asText().equals("公开原始标记-purchase_intent"),"unprojectable public analysis remains an input, with no retry gate");
            f.invalidFactor.set("");f.failModel.set(true);int replies=f.replyCalls.get(),sends=f.aiSends.get();
            f.send("model-failed","多少钱");task=f.done("model-failed");noRetry(task);
            check(task.path("phase").asText().equals("failed")&&f.replyCalls.get()==replies+1&&f.aiSends.get()==sends&&!task.has("sync_receipt"),"actual model failure has no generated fallback or forced delivery");
            f.failModel.set(false);f.rejectSend.set(503);f.send("channel-failed","多少钱");task=f.done("channel-failed");noRetry(task);
            check(task.path("phase").asText().equals("failed")&&f.aiSends.get()==sends&&!task.has("sync_receipt"),"actual channel failure has no fabricated sent receipt");
            replies=f.replyCalls.get();posts=f.analysisPosts.get();f.reopen();
            for(int i=0;i<3;i++)f.call("GET","analysis/status",null);
            check(f.replyCalls.get()==replies&&f.aiSends.get()==sends&&f.analysisPosts.get()==posts,"restart and reads do not replay failed model, save or send operations");
            f.rejectSend.set(0);f.send("new-input","继续回答");f.sent(f.done("new-input"),"new-input");
            check(f.aiSends.get()==sends+1,"fresh customer input still proceeds after historical technical failures");f.healthy();
        }
        System.out.println("AutomaticSalesRetryContractCheck passed: no review/retry gate, auxiliary persistence/raw projection isolation, actual model/channel failure without fallback, read/restart idempotency, and fresh input progression.");
    }
}
