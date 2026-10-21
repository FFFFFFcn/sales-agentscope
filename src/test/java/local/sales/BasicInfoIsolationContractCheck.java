package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import static local.sales.RoundScoreHarnessContractCheck.*;

/** Full native Python SOP, real local HTTP receipts and strict candidate isolation; no provider calls. */
public final class BasicInfoIsolationContractCheck {
    static void overlap(CountDownLatch batch) throws Exception {
        batch.countDown();
        if (!batch.await(5, TimeUnit.SECONDS)) throw new AssertionError("analysis batch did not overlap");
    }
    public static void main(String[] args) throws Exception {
        Path temp=Files.createTempDirectory("parallel-sales-harness-");
        Path store=temp.resolve("store.json");
        ObjectNode target=obj("repurchase_target_id","T","version_no",1,"core_product_id","P","cycle_product_id","P",
                "products",new JsonNode[]{obj("product_id","P","name","测试商品","specification","1瓶")});
        ObjectNode profile=obj("profile_id","p1","customer_id","1","enterprise_id","5","version_no",1,"ended_at",null,
                "repurchase_target_id","T","target_snapshot",target,"orders",new JsonNode[0]);
        ObjectNode ctx=obj("profile_id","p1","profile_version",1,"analysis_revision",0,"conversation_id","10","control_version",1,"through_message_key",null);
        ObjectNode dynamics=obj("profile_id","p1","sync_context",ctx,"analysis_status","NOT_ANALYZED","repurchase_target",target,
                "initial_stage","LV1","current_stage","LV1","current_round_score",99,"customer_states",new String[]{"旧标签"},
                "concern",null,"intent","旧意图","ai_action_suggestion","旧建议","recommended_script","旧话术","emotion_score",66,
                "purchase_intent_score",99,"predicted_repurchase_rate",null);
        dynamics.set("sync_context",ctx);
        ArrayNode messages=JSON.createArrayNode();
        AtomicInteger seq=new AtomicInteger(), patches=new AtomicInteger(), posts=new AtomicInteger(), sends=new AtomicInteger(),
                basicCalls=new AtomicInteger(), emotionCalls=new AtomicInteger(), purchaseCalls=new AtomicInteger(), concernCalls=new AtomicInteger(), scoreCalls=new AtomicInteger(), replyCalls=new AtomicInteger();
        AtomicReference<String> upstreamMode=new AtomicReference<>("AUTO");
        AtomicInteger upstreamVersion=new AtomicInteger(1);
        AtomicBoolean rejectSales=new AtomicBoolean();
        AtomicBoolean cancelInReply=new AtomicBoolean();
        AtomicReference<HarnessServer> runningApp=new AtomicReference<>();
        AtomicReference<JsonNode> savedPayload=new AtomicReference<>();
        AtomicReference<Throwable> serverFailure=new AtomicReference<>();
        Map<String,JsonNode> receipts=new java.util.concurrent.ConcurrentHashMap<>();
        CountDownLatch batchOne=new CountDownLatch(2),batchTwo=new CountDownLatch(3);
        HttpServer server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/",ex->{try {
            String path=ex.getRequestURI().getPath(),method=ex.getRequestMethod();
            JsonNode body=method.equals("GET")?obj():JSON.readTree(ex.getRequestBody());
            JsonNode data=obj();int status=200;
            synchronized(profile) {
                if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5","name","员工");
                else if(path.equals("/enterprise/current"))data=obj("enterprise_id","5");
                else if(path.equals("/customer/1"))data=obj("customer_id","1","enterprise_id","5","conversation_id","10","current_profile_id","p1","diseases",new String[0]);
                else if(path.equals("/conversation/10"))data=obj("conversation_id","10","customer_id","1","reception_mode",upstreamMode.get(),"control_version",upstreamVersion.get(),"last_message_seq",seq.get());
                else if(path.equals("/conversation/reception/10")) {
                    if(body.path("expected_control_version").asInt()!=upstreamVersion.get())status=409;
                    else {
                        boolean changed=!upstreamMode.get().equals(body.path("reception_mode").asText());
                        upstreamMode.set(body.path("reception_mode").asText());if(changed)upstreamVersion.incrementAndGet();
                        ctx.put("control_version",upstreamVersion.get());
                        data=obj("reception_mode",upstreamMode.get(),"control_version",upstreamVersion.get(),"changed",changed);
                    }
                }
                else if(path.equals("/customer-profile/p1")) {
                    if(method.equals("PATCH")) {
                        check(body.size()==2&&body.has("emotion_summary")&&body.has("expected_version"),"only emotion profile writes, never rejected profile candidates");
                        check(body.path("expected_version").equals(profile.path("version_no")),"emotion CAS");
                        profile.set("emotion_summary",body.path("emotion_summary"));profile.put("version_no",profile.path("version_no").asInt()+1);
                        ctx.set("profile_version",profile.path("version_no"));patches.incrementAndGet();dynamics.put("analysis_status","STALE");
                    }
                    data=profile.deepCopy();
                } else if(path.equals("/conversation/messages/10")) {
                    ArrayNode reverse=JSON.createArrayNode();for(int i=messages.size()-1;i>=0;i--)reverse.add(messages.get(i));
                    data=obj("items",reverse,"has_more",false);
                } else if(path.equals("/conversation/message/sync")) {
                    String key=body.path("message_key").asText();data=receipts.get(key);
                    if(data==null) {
                        if(body.path("sender_type").asInt()==3) {
                            check(!rejectSales.get(),"failed sales save must not send reply");
                            check(savedPayload.get()!=null&&dynamics.path("analysis_status").asText().equals("READY"),"reply after verified sales save");sends.incrementAndGet();
                            check(body.path("content").path("text").asText().equals(savedPayload.get().path("analysis").path("recommended_script").asText()),"actual reply matches saved script");
                        }
                        int n=seq.incrementAndGet();
                        messages.add(obj("conversation_id","10","message_id","m"+n,"message_key",key,"seq",n,"sender_type",body.path("sender_type"),"message_type",1,"content",body.path("content"),"customer_profile_id","p1"));
                        ctx.put("through_message_key",key);dynamics.put("analysis_status","STALE");
                        data=obj("conversation_id","10","message_id","m"+n,"seq",n,"created",true,"customer_profile_id","p1");receipts.put(key,data);
                    }
                } else if(path.equals("/customer/1/realtime-dynamics"))data=dynamics.deepCopy();
                else if(path.equals("/customer/realtime-dynamics/1")) {
                    posts.incrementAndGet();
                    check(body.path("context").equals(ctx),"one common current snapshot");
                    JsonNode analysis=body.path("analysis");
                    check(analysis.size()==10&&analysis.path("customer_states").isArray()&&analysis.path("customer_states").isEmpty(),"all ten fields; deferred states empty");
                    check(analysis.path("purchase_intent_score").asInt()==20&&analysis.path("recommended_script").asText().equals("本轮测试回复"),"current purchase and reply");

                    check(analysis.path("emotion_score").isNull()&&analysis.path("predicted_repurchase_rate").isNull()&&analysis.path("calibration_metadata").isNull(),"unknown fields explicit null");

                    if(rejectSales.get()){status=503;data=obj();}
                    else {
                        savedPayload.set(body.deepCopy());analysis.fields().forEachRemaining(field->dynamics.set(field.getKey(),field.getValue()));
                        dynamics.set("initial_stage",body.path("stage_assessment").path("initial_stage"));dynamics.set("current_stage",body.path("stage_assessment").path("current_stage"));
                        ctx.put("analysis_revision",ctx.path("analysis_revision").asInt()+1);dynamics.put("analysis_revision",ctx.path("analysis_revision").asInt());dynamics.put("analysis_status","READY");
                        profile.set("analyzed_through_message_key",body.path("context").path("through_message_key"));
                        data=obj("request_id",body.path("request_id"),"profile_id","p1","profile_version",profile.path("version_no"),"analysis_revision",ctx.path("analysis_revision"),"analyzed_at","fixture-now");
                    }
                } else if(path.contains("knowledge"))data=obj("items",new JsonNode[0],"total",0);
                else throw new AssertionError("unexpected upstream "+method+" "+path);
            }
            byte[] bytes=obj("code",status,"data",data).toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);
            ex.sendResponseHeaders(status,bytes.length);ex.getResponseBody().write(bytes);
        }catch(Throwable failure){serverFailure.compareAndSet(null,failure);ex.sendResponseHeaders(500,-1);}finally{ex.close();}});
        server.start();
        Files.writeString(temp.resolve("auth.json"),obj("base_url","http://127.0.0.1:"+server.getAddress().getPort()).toString());
        BusinessGateway gateway=new BusinessGateway(temp.resolve("auth.json"),"fixture-token",temp.resolve("receipts.json"));

        String rejectedRaw="{\"address\":null,\"gender\":null,\"phone\":null,\"diseases\":[{\"value\":\"左膝不舒服\",\"status\":\"asserted\",\"evidence\":\"持续半年了。\",\"assertion\":\"symptom\",\"subject\":\"self\"}]}";
        HarnessServer.ReplyRunner basic=(a,b,c,p)->{
            basicCalls.incrementAndGet();
            if(c.equals("binding-conflict"))try {
                JsonNode current=call(runningApp.get(),"GET","messages",null);
                call(runningApp.get(),"PATCH","reception",obj("reception_mode","HUMAN","reason","isolated control fence","expected_control_version",current.path("control_version")));
            }catch(Exception failure){throw new RuntimeException(failure);}
            if(c.equals("malformed"))return "invalid basic analysis";
            if(c.equals("valid-empty"))return obj("address",null,"gender",null,"phone",null,"diseases",new JsonNode[0]).toString();
            return rejectedRaw;
        };
        HarnessServer.ReplyRunner emotion=(a,b,c,p)->{emotionCalls.incrementAndGet();return obj("emotion_summary",obj("text","平静","evidence",null),"confidence",0,"response_guidance","简短回应").toString();};
        HarnessServer.ReplyRunner purchase=(a,b,c,p)->{try{purchaseCalls.incrementAndGet();return obj("purchase_intent_score",20,"category","consultation","evidence",JSON.readTree(p.substring(p.indexOf('{'))).path("new_customer_message"),"response_guidance","回应").toString();}catch(Exception failure){throw new RuntimeException(failure);}};
        ConcernAnalysisAgent.Runner concern=input->{concernCalls.incrementAndGet();return obj("intent",obj("text","补充病情时长","evidence",input.path("current_message").path("text")),"concerns",new JsonNode[0],"ai_action_suggestion",obj("text","回应当前信息","material_keys",new String[0])).toString();};
        RoundScoreAgent.Runner score=input->{scoreCalls.incrementAndGet();return obj("behaviors",new JsonNode[0],"upgrade_signals",new JsonNode[0],"downgrade_signals",new JsonNode[0]).toString();};
        HarnessServer.ReplyRunner reply=(a,b,c,p)->{throw new AssertionError("Java model must never run; native Python SOP owns reply");};
        AtomicInteger pythonCalls=new AtomicInteger();
        PythonReception.Runner reception=command->{
            pythonCalls.incrementAndGet();
            check(command.path("context").path("analyses").isMissingNode()||command.path("context").path("analyses").isEmpty(),"no rejected candidate injected into Python context");
            check(!command.toString().contains("unsupported_basic_info_value")&&!command.toString().contains("invalid basic analysis"),"failed output is isolated from SOP input");
            String script="""
                import asyncio,json,sys
                sys.path.insert(0,sys.argv[1])
                from reception_agent import handle
                from agentscope.state import AgentState
                async def runner(stage,prompt,data,saved):
                    state=AgentState.model_validate(saved) if saved else AgentState()
                    if stage=='analysis':
                        current=data['new_customer_message']
                        value=dict(updates=[dict(field='duration',status='answered',value=current,evidence=current,source='current')],control='continue',control_evidence=None,optional_question=None,turn_mode='sop',turn_evidence=current)
                    else:
                        value=dict(text='本轮测试回复',asked_target=data['projection']['question_target'])
                    return value,state.model_dump(mode='json')
                print(json.dumps(asyncio.run(handle(json.load(sys.stdin),runner)),ensure_ascii=True))
                """;
            try {
                ProcessBuilder processBuilder=new ProcessBuilder(System.getProperty("sales.test.python"),"-c",script,System.getProperty("sales.test.scripts"));
                processBuilder.environment().put("PYTHONDONTWRITEBYTECODE","1");
                processBuilder.environment().remove("DEEPSEEK_API_KEY");
                processBuilder.environment().remove("SALES_RECEPTION_DIAGNOSTIC_PATH");
                processBuilder.redirectError(temp.resolve("native-sop-stderr.log").toFile());
                Process process=processBuilder.start();
                try(var input=process.getOutputStream()){input.write(command.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8));}
                byte[] response=process.getInputStream().readAllBytes();
                check(process.waitFor(20,TimeUnit.SECONDS)&&process.exitValue()==0,"offline native SOP exits successfully");
                return (ObjectNode)JSON.readTree(response);
            }catch(Exception failure){throw new java.io.IOException("offline_native_sop_failed",failure);}
        };
        HarnessServer app=new HarnessServer(gateway,store,reply,emotion,purchase,concern,basic,score,reception);runningApp.set(app);
        try {
            for(String request:new String[]{"grounding-rejected","malformed","valid-empty"}) {
                int basicBefore=basicCalls.get(),postsBefore=posts.get(),sendsBefore=sends.get(),pythonBefore=pythonCalls.get();
                JsonNode original=send(request,"持续半年了。");
                JsonNode receipt=call(app,"POST","customer-messages",original);
                JsonNode job=settled(store,request);
                check(job.path("phase").asText().equals("visible"),"candidate failure must not interrupt real reception: "+job);
                check(basicCalls.get()==basicBefore+1,"exactly one basic model call; no automatic retry");
                check(posts.get()==postsBefore+1&&sends.get()==sendsBefore+1,"one full analysis save and one formal AI send");
                check(job.path("analysis_persistence_status").asText().equals("saved")&&job.path("analysis_writeback_receipt").path("persistence_status").asText().equals("saved"),"verified complete sales analysis saved");
                check(job.path("reception_result").path("run_state").path("steps").isArray()&&job.path("reception_result").path("run_state").path("steps").size()>0,"real native SOPEngine state, not a mocked SOP envelope");
                check(pythonCalls.get()>=pythonBefore+3,"native prepare/reply/delivered execute");
                if(!request.equals("valid-empty")) {
                    check(job.path("basic_info_status").asText().equals("failed")&&job.path("basic_info_availability").asText().equals("unavailable")&&job.path("basic_info_persistence_status").asText().equals("not_saved"),"failed candidate never reported successful");
                    check(!job.has("basic_info_analysis")&&job.path("basic_info_failure_scope").asText().equals("output_validation"),"no rejected candidate usable as analysis");
                    check(job.path("basic_info_raw").asText().equals(request.equals("malformed")?"invalid basic analysis":rejectedRaw),"original raw evidence retained exactly");
                    if(request.equals("grounding-rejected"))check(job.path("basic_info_error").asText().equals("IOException: unsupported_basic_info_value"),"original precise rejection preserved");
                    JsonNode events=call(app,"GET","events",null);
                    check(java.util.stream.StreamSupport.stream(events.path("items").spliterator(),false).anyMatch(row->row.path("type").asText().equals("BASIC_INFO_FAILED")&&row.path("payload").path("candidate_isolated").asBoolean()),"failure event retained explicitly isolated");
                } else check(job.path("basic_info_status").asText().equals("completed")&&job.path("basic_info_availability").asText().equals("available"),"valid empty extraction remains completed");
                JsonNode history=call(app,"GET","messages",null);
                check(java.util.stream.StreamSupport.stream(history.path("items").spliterator(),false).anyMatch(row->row.path("message_id").asText().equals(job.path("sync_receipt").path("message_id").asText())&&row.path("seq").asLong()==job.path("sync_receipt").path("seq").asLong()&&row.path("role").asText().equals("ai")&&row.path("content").asText().equals("本轮测试回复")),"formal message identity/seq/role/body verified");
                int pythonAfter=pythonCalls.get();
                check(call(app,"POST","customer-messages",original).equals(receipt)&&basicCalls.get()==basicBefore+1&&sends.get()==sendsBefore+1&&pythonCalls.get()==pythonAfter,"duplicate original request never reruns models/SOP or sends twice");
            }
            int sendsBefore=sends.get(),postsBefore=posts.get(),pythonBefore=pythonCalls.get();
            call(app,"POST","customer-messages",send("binding-conflict","持续半年了。"));
            JsonNode conflict=settled(store,"binding-conflict");
            check(conflict.path("phase").asText().equals("review")&&conflict.path("basic_info_error").asText().contains("basic_info_binding_conflict"),"control binding conflict remains fatal even with invalid candidate");
            check(sends.get()==sendsBefore&&posts.get()==postsBefore&&pythonCalls.get()==pythonBefore,"identity/control failure cannot enter SOP, analysis save or AI delivery");
            check(serverFailure.get()==null,"fixture upstream assertions: "+serverFailure.get());
            System.out.println("PASS basic-info isolation: exact raw/error retained; invalid JSON/grounding unavailable; native Python SOPEngine + complete analysis CAS save/readback + formal AI receipt; one model call; duplicate idempotence; no candidate profile writes; control conflict still blocks.");
        } finally {app.shutdown();server.stop(0);}
    }
    private static JsonNode settled(Path store,String request)throws Exception {
        long until=System.nanoTime()+TimeUnit.SECONDS.toNanos(30);
        while(System.nanoTime()<until) {
            JsonNode job=customer(store).path("jobs").path(request);
            if(java.util.Set.of("suggested","visible","review","cancelled").contains(job.path("phase").asText()))return job;
            Thread.sleep(20);
        }
        throw new AssertionError("unfinished isolated request "+request);
    }
}
