package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import java.nio.file.Path;
import java.util.Set;
import java.util.concurrent.TimeUnit;

/** Split native reception receives all current factors and preserves the host-owned execution binding. */
public final class PythonReceptionHarnessContractCheck {
    private static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    public static void main(String[] args)throws Exception {
        try(ReplyExecutionContractCheck.Fixture f=new ReplyExecutionContractCheck.Fixture()) {
            JsonNode accepted=f.send("native","多少钱");JsonNode task=f.done("native");f.sent(task,"native");
            JsonNode prepared=f.prepareCommands.get("native"),joined=f.replyCommands.get("native");
            check(prepared!=null&&joined!=null&&prepared.path("action").asText().equals("prepare")&&joined.path("action").asText().equals("reply_prepared"),"actual production path performs prepare then one joined reply");
            check(joined.path("binding").equals(prepared.path("binding"))&&joined.path("prepared").path("binding").equals(prepared.path("binding"))
                    &&joined.path("prepared").path("prepared_binding").equals(prepared.path("binding")),"prepare and reply retain exact host scope/request/conversation/revision binding");
            for(String field:new String[]{"prior_messages","new_customer_message","interrupted_customer_messages","unanswered_customer_messages"})
                check(joined.path("context").path(field).equals(prepared.path("context").path(field)),"joined reply retains original input: "+field);
            for(String factor:new String[]{"basic_info","emotion","purchase_intent","concern","round_score"})
                check(joined.path("context").path("analyses").path(factor).path("value").isObject(),"reply waits for current factor: "+factor);
            check(task.path("reception_result").path("reply_result_version").asText().equals("plaintext-v1")
                    &&task.path("reception_result").path("reply_text").asText().equals(f.body("native")),"public plaintext result is persisted independently of SOP metadata");
            check(task.path("reception_prepare_result").path("prepared_version").asText().equals("reception-prepare-v1")
                    &&task.path("reception_result").path("run_state").path("id").equals(task.path("reception_result").path("sop_run_id")),"real original prepared envelope and usable SOP run are retained");
            int replies=f.replyCalls.get(),sends=f.aiSends.get();long revision=f.customer().path("input_revision").asLong();
            check(f.send("native","多少钱").equals(accepted)&&f.replyCalls.get()==replies&&f.customer().path("input_revision").asLong()==revision,"duplicate original request never re-runs native reply or increases input revision");
            f.reopen();check(f.send("native","多少钱").equals(accepted)&&f.replyCalls.get()==replies&&f.aiSends.get()==sends,"restart reads original completion without model or send replay");

            for(String fault:new String[]{"scope","request","watermark","protocol-version","prepare-throw"}) {
                f.protocolFault.set(fault);String id="invalid-"+fault;sends=f.aiSends.get();f.send(id,"多少钱");JsonNode invalid=f.done(id);
                check(invalid.path("phase").asText().equals("failed")&&!invalid.has("sync_receipt")&&f.aiSends.get()==sends,"invalid host binding or actual preparation failure does not send: "+fault);
                check(!f.replyCommands.containsKey(id),"unowned or unavailable prepared result never reaches a customer reply: "+fault);
            }
            f.protocolFault.set("sop-version");sends=f.aiSends.get();f.send("optional-sop-version","多少钱");f.sent(f.done("optional-sop-version"),"optional-sop-version");
            check(f.aiSends.get()==sends+1,"optional SOP metadata version cannot reject existing plaintext");
            f.protocolFault.set("");f.invalidMetadata.set(true);f.send("optional-state","多少钱");f.sent(f.done("optional-state"),"optional-state");
            f.invalidMetadata.set(false);f.mode("HUMAN");sends=f.aiSends.get();f.send("native-human","多少钱");JsonNode human=f.done("native-human");
            check(human.path("phase").asText().equals("suggested")&&f.aiSends.get()==sends&&f.replyCommands.containsKey("native-human"),"native HUMAN invocation keeps sales recommendation without customer send");
            f.healthy();
        }
        System.out.println("PythonReceptionHarnessContractCheck passed: full-factor reply_prepared, exact original bindings/inputs, plaintext and SOP persistence, duplicate/restart, scope/request/watermark/protocol failure, optional metadata isolation and HUMAN suggestion.");
    }
    static JsonNode settled(Path store,String id,boolean expectDelivery)throws Exception {
        long deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(15);JsonNode last=null;
        while(System.nanoTime()<deadline) {
            last=RoundScoreHarnessContractCheck.customer(store).path("jobs").path(id);
            if(Set.of("failed","superseded","suggested","review","cancelled").contains(last.path("phase").asText()))return last;
            if(last.path("phase").asText().equals("visible")&&(!expectDelivery||last.path("reception_delivery_status").asText().equals("confirmed")))return last;
            Thread.sleep(25);
        }
        throw new AssertionError("unfinished reception "+id+": "+(last==null?"missing":last.path("phase")));
    }
}
