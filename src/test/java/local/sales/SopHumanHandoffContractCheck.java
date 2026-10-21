package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/** Isolated prepared and legacy SOP control integration. No real business or model calls. */
public final class SopHumanHandoffContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static final ArrayNode checks=JSON.createArrayNode();
    private static ObjectNode obj(Object... pairs) {
        ObjectNode value=JSON.createObjectNode();
        for(int i=0;i<pairs.length;i+=2)value.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));
        return value;
    }
    private static void check(boolean valid,String label) {if(!valid)throw new AssertionError(label);checks.add(label);}
    private static Object call(Method method,Object target,Object... arguments)throws Exception {
        try{return method.invoke(target,arguments);}
        catch(InvocationTargetException failure){if(failure.getCause() instanceof Exception cause)throw cause;throw failure;}
    }

    private static final class Fixture implements AutoCloseable {
        final Path temp=Files.createTempDirectory("sop-human-handoff-");
        final AtomicReference<String> mode=new AtomicReference<>("AUTO"),fault=new AtomicReference<>(""),text=new AtomicReference<>("");
        final AtomicReference<String> control=new AtomicReference<>("handoff"),evidence=new AtomicReference<>("");
        final AtomicReference<String> replyText=new AtomicReference<>("我来协助处理您的诉求。");
        final AtomicInteger version=new AtomicInteger(1),seq=new AtomicInteger(),rules=new AtomicInteger(),pythonCalls=new AtomicInteger(),modelCalls=new AtomicInteger(),messagePosts=new AtomicInteger();
        final AtomicReference<Throwable> failure=new AtomicReference<>();
        final Map<String,JsonNode> ruleReceipts=new java.util.concurrent.ConcurrentHashMap<>(),ruleBodies=new java.util.concurrent.ConcurrentHashMap<>();
        final HttpServer stub=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        final Method bind=HarnessServer.class.getDeclaredMethod("bindBusiness",String.class);
        final Method prepare=HarnessServer.class.getDeclaredMethod("prepareReception",String.class,String.class,String.class,String.class,String.class);
        final Method reply=HarnessServer.class.getDeclaredMethod("receptionReply",String.class,String.class,String.class,String.class,String.class,ObjectNode.class,ObjectNode.class);
        final Method apply=HarnessServer.class.getDeclaredMethod("applySopReception",String.class,String.class,ObjectNode.class,ObjectNode.class);
        final Method allowed=HarnessServer.class.getDeclaredMethod("autoDeliveryAllowed",ObjectNode.class,JsonNode.class);
        HarnessServer app;
        Fixture()throws Exception {
            for(Method method:new Method[]{bind,prepare,reply,apply,allowed})method.setAccessible(true);
            stub.createContext("/",exchange->{
                try {
                    String path=exchange.getRequestURI().getPath();JsonNode body=exchange.getRequestMethod().equals("GET")?obj():JSON.readTree(exchange.getRequestBody());
                    JsonNode data=obj();int status=200;
                    if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5");
                    else if(path.equals("/customer/1"))data=obj("customer_id","1","enterprise_id","5","conversation_id","10","current_profile_id","p1");
                    else if(path.equals("/conversation/10"))data=obj("conversation_id","10","customer_id","1","reception_mode",mode.get(),"control_version",version.get(),"last_message_seq",seq.get());
                    else if(path.equals("/conversation/messages/10"))data=obj("items",new JsonNode[]{obj("conversation_id","10","message_id","m"+seq.get(),"message_key","mk"+seq.get(),"seq",seq.get(),"sender_type",1,"message_type",1,"customer_profile_id","p1","content",obj("text",text.get()))},"has_more",false);
                    else if(path.equals("/conversation/human-reception/10")) {
                        rules.incrementAndGet();String key=body.path("event_key").asText();data=ruleReceipts.get(key);
                        if(data==null) {
                            check(body.path("expected_control_version").asInt()==version.get(),"new event uses original control CAS");
                            boolean changed=!mode.get().equals("HUMAN");if(changed){mode.set("HUMAN");version.incrementAndGet();}
                            data=obj("reception_mode","HUMAN","control_version",version.get(),"changed",changed);
                            ruleBodies.put(key,body.deepCopy());ruleReceipts.put(key,data.deepCopy());
                        } else check(ruleBodies.get(key).equals(body),"retry preserves exact permanent event payload");
                        if(fault.get().equals("lost-response"))status=503;
                    } else if(path.equals("/conversation/message/sync")){messagePosts.incrementAndGet();throw new AssertionError("customer send forbidden");}
                    else throw new AssertionError("unexpected fixture request: "+path);
                    byte[] bytes=obj("code",status,"data",data).toString().getBytes(StandardCharsets.UTF_8);
                    exchange.sendResponseHeaders(status,bytes.length);exchange.getResponseBody().write(bytes);
                } catch(Throwable error){failure.compareAndSet(null,error);exchange.sendResponseHeaders(500,-1);}
                finally {exchange.close();}
            });
            stub.start();Files.writeString(temp.resolve("auth.json"),obj("base_url","http://127.0.0.1:"+stub.getAddress().getPort()).toString());
            HarnessServer.ReplyRunner noModel=(a,b,c,d)->{modelCalls.incrementAndGet();throw new AssertionError("model call forbidden");};
            PythonReception.Runner python=command->{
                pythonCalls.incrementAndGet();String action=command.path("action").asText();
                ObjectNode result=obj("version",PythonReception.VERSION,"engine","agentscope.sop.SOPEngine","sdk_version","2.0.9",
                        "binding",command.path("binding"),"sop_id",command.path("sop_id"),"sop_version",command.path("sop_version"),"sop_run_id","fixture-run",
                        "run_state",obj("id","fixture-run"),"analysis",obj("control",control.get(),"control_evidence",evidence.get()),
                        "projection",obj("control",control.get()),"reply_result_version","plaintext-v1","reply_text",action.equals("prepare")?null:replyText.get());
                if(action.equals("prepare")){result.put("prepared_version",PythonReception.PREPARATION_VERSION);result.set("prepared_binding",command.path("binding"));}
                return result;
            };
            app=new HarnessServer(new BusinessGateway(temp.resolve("auth.json"),"fixture-token",temp.resolve("receipts.json")),temp.resolve("store.json"),
                    noModel,noModel,noModel,null,noModel,null,python);
        }
        ObjectNode current()throws Exception{return (ObjectNode)call(bind,app,"1");}
        ObjectNode job(String id,String message)throws Exception {
            text.set(message);evidence.set(message);seq.incrementAndGet();ObjectNode c=current();
            ObjectNode task=obj("request_id",id,"text",message,"phase","processing","through_seq",seq.get(),"control_version",version.get(),
                    "business_control_version",version.get(),"emotion_checked",true,"auto_delivery_allowed",mode.get().equals("AUTO"));
            c.withObject("jobs").set(id,task);c.put("last_job",id);return task;
        }
        String owner()throws Exception{return "business-"+current().path("scope").asText();}
        String original(){return obj("prior_messages",new JsonNode[0],"new_customer_message",text.get(),"interrupted_customer_messages",new JsonNode[0]).toString();}
        ObjectNode prepare(String id)throws Exception{return (ObjectNode)call(prepare,app,owner(),"10",id,text.get(),original());}
        ObjectNode reply(String id,ObjectNode prepared)throws Exception{return (ObjectNode)call(reply,app,owner(),"10",id,text.get(),original(),obj(),prepared);}
        boolean allowed(ObjectNode task)throws Exception{return (boolean)call(allowed,null,current(),task);}
        void auto()throws Exception {if(!mode.get().equals("AUTO")){mode.set("AUTO");version.incrementAndGet();}control.set("handoff");current();}
        JsonNode recover(String id)throws Exception{return app.dispatch("POST","/api/business/customers/1/reception/recover",Map.of(),obj("request_id",id));}
        @Override public void close(){app.shutdown();stub.stop(0);}
    }

    public static void main(String[] args)throws Exception {
        try(Fixture f=new Fixture()) {
            ObjectNode refund=f.job("refund","我要退款，请转人工"),prepared=f.prepare("refund");
            check(f.mode.get().equals("HUMAN")&&refund.path("handoff_status").asText().equals("confirmed"),"prepared refund commits independently confirmed HUMAN");
            check(refund.path("handoff_event").path("rule_code").asText().equals("customer_sop_handoff")&&!f.allowed(refund),"refund suppresses automatic preview and delivery");
            int rules=f.rules.get();ObjectNode result=f.reply("refund",prepared);
            check(!result.path("reply_text").asText().isBlank()&&refund.path("reception_status").asText().equals("completed"),"HUMAN preserves generated sales recommendation and SOP result");
            check(f.rules.get()==rules&&!f.allowed(refund),"joined reply does not duplicate prepared handoff or enable sending");
            f.job("already-human","我要投诉");f.prepare("already-human");check(f.rules.get()==rules,"already HUMAN complaint creates no extra event");

            f.auto();ObjectNode legacy=f.job("legacy","请转人工");f.reply("legacy",null);
            check(f.mode.get().equals("HUMAN")&&legacy.path("handoff_status").asText().equals("confirmed")&&!f.allowed(legacy),"legacy single-call SOP also commits HUMAN and suppresses delivery");

            f.auto();ObjectNode historical=f.job("historical","好的");f.evidence.set("我要退款");
            f.prepare("historical");
            check(f.mode.get().equals("AUTO")&&!historical.has("handoff_event")&&f.allowed(historical),"history-only handoff metadata cannot change reception or deny current reply permission");
            check(historical.path("handoff_error_code").asText().equals("invalid_sop_handoff"),"invalid evidence has a distinct non-retryable error code");
            historical.put("phase","review").put("reason_code","invalid_sop_handoff");int rejectedRules=f.rules.get(),rejectedCalls=f.pythonCalls.get();
            try{f.recover("historical");throw new AssertionError("invalid evidence recovery accepted");}catch(RuntimeException expected){check(f.rules.get()==rejectedRules&&f.pythonCalls.get()==rejectedCalls,"invalid evidence has no event to recover or inference to replay");}
            f.control.set("pause");ObjectNode pause=f.job("pause","先不聊了");f.prepare("pause");
            check(f.mode.get().equals("AUTO")&&!pause.has("handoff_event"),"pause request is not a human handoff");
            f.control.set("continue");ObjectNode draft=f.job("draft-only","继续介绍吧");f.replyText.set("已经为您转交专人处理。");f.reply("draft-only",null);f.replyText.set("我来协助处理您的诉求。");
            check(f.mode.get().equals("AUTO")&&!draft.has("handoff_event"),"generated reply text never grants handoff authority");

            f.control.set("handoff");ObjectNode binding=f.job("binding","请转人工"),input=obj("action","prepare","binding",obj("scope",f.owner(),"conversation_id","10","request_id","old","through_seq",binding.path("through_seq")),"context",obj("new_customer_message",binding.path("text")));
            ObjectNode wrong=obj("binding",input.path("binding"),"analysis",obj("control","handoff","control_evidence","请转人工"),"projection",obj("control","handoff"));
            try{call(f.apply,f.app,f.owner(),"binding",input,wrong);throw new AssertionError("wrong binding accepted");}catch(java.io.IOException expected){check(!binding.has("handoff_event")&&f.mode.get().equals("AUTO")&&f.allowed(binding),"another request binding cannot change reception or deny the current reply");}
            ((ObjectNode)input.path("binding")).put("request_id","binding");wrong.set("binding",input.path("binding").deepCopy());((ObjectNode)wrong.path("analysis")).put("control","continue");
            try{call(f.apply,f.app,f.owner(),"binding",input,wrong);throw new AssertionError("projection-only handoff accepted");}catch(java.io.IOException expected){check(!binding.has("handoff_event")&&f.mode.get().equals("AUTO")&&f.allowed(binding),"projection handoff alone cannot change reception or deny current reply permission");}

            ObjectNode pending=f.job("recover","我要投诉" );f.fault.set("lost-response");
            f.prepare("recover");check(pending.path("handoff_status").asText().equals("pending")&&!f.allowed(pending),"uncertain handoff remains pending while prepared public analysis is retained");
            check(pending.path("handoff_error_code").asText().equals("sop_handoff_sync_unconfirmed"),"gateway uncertainty has a recoverable error code distinct from invalid evidence");
            pending.put("phase","review").put("reason_code","python_intake_preparation_error");
            int calls=f.pythonCalls.get();JsonNode event=pending.path("handoff_event").deepCopy();f.fault.set("");JsonNode recovered=f.recover("recover");
            check(recovered.path("status").asText().equals("confirmed")&&pending.path("handoff_status").asText().equals("confirmed"),"recovery confirms saved original event");
            check(f.pythonCalls.get()==calls&&pending.path("handoff_event").equals(event)&&!f.allowed(pending),"recovery does not rerun Python or change event identity or permit send");
            check(!pending.has("handoff_error_code")&&pending.path("reason_code").asText().equals("sop_handoff_recovered"),"successful recovery clears the unconfirmed error without claiming a reply exists");
            check(pending.path("phase").asText().equals("review")&&!pending.has("reply_text"),"recovery preserves review state without inventing a generated reply");

            f.auto();ObjectNode stale=f.job("later-auto","请转人工");f.fault.set("lost-response");
            f.prepare("later-auto");check(stale.path("handoff_status").asText().equals("pending"),"second uncertain event preserved without discarding preparation");
            stale.put("phase","review").put("reason_code","python_intake_preparation_error");f.auto();f.fault.set("");calls=f.pythonCalls.get();f.recover("later-auto");
            check(f.mode.get().equals("AUTO")&&stale.path("handoff_stale_event").asBoolean()&&!f.allowed(stale)&&f.pythonCalls.get()==calls,"old receipt recovery preserves later explicit AUTO and keeps old reply suppressed");
            check(f.failure.get()==null&&f.modelCalls.get()==0&&f.messagePosts.get()==0,"zero unexpected API calls, real model calls or customer message writes");
            ObjectNode evidence=obj("status","passed","scope","isolated loopback stub and temporary stores","checks",checks,
                    "python_fixture_calls",f.pythonCalls.get(),"model_calls",f.modelCalls.get(),"customer_message_posts",f.messagePosts.get(),"rule_posts",f.rules.get());
            if(args.length>0){Path output=Path.of(args[0]);Files.createDirectories(output.toAbsolutePath().getParent());Files.writeString(output,JSON.writerWithDefaultPrettyPrinter().writeValueAsString(evidence)+"\n");}
            System.out.println("SopHumanHandoffContractCheck passed: "+checks.size()+" checks; prepared and legacy handoff, current evidence, recovery, HUMAN suppression; isolated fixture only.");
        }
    }
}
