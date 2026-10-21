package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/** Isolated unified reception, anger handoff and sales-only suggestion checks. No real API/model calls. */
public final class UnifiedReceptionContractCheck {
    static final ObjectMapper JSON = new ObjectMapper();
    static ObjectNode obj(Object... pairs) {
        ObjectNode n=JSON.createObjectNode();
        for(int i=0;i<pairs.length;i+=2)n.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));
        return n;
    }
    static void check(boolean good,String label) { if(!good)throw new AssertionError(label); }
    static JsonNode call(HarnessServer app,String method,String op,JsonNode body)throws Exception {
        return app.dispatch(method,"/api/business/customers/1/"+op,Map.of(),body==null?obj():body);
    }
    static ObjectNode send(String id,String text) { return obj("client_message_id",id,"conversation_id","10","text",text); }
    static JsonNode customer(Path store)throws Exception {
        return HarnessStateStore.read(store).path("business_customers").elements().next();
    }
    static JsonNode settled(Path store,String request)throws Exception {
        long end=System.nanoTime()+TimeUnit.SECONDS.toNanos(15);JsonNode task=obj();
        while(System.nanoTime()<end) {
            if(Files.exists(store)||Files.exists(store.resolveSibling(store.getFileName()+".state").resolve("manifest.json"))) {
                task=customer(store).path("jobs").path(request);
                String phase=task.path("phase").asText();
                boolean transientReview=phase.equals("review")&&task.path("completed_at").asText("").isBlank()&&!task.path("reason_code").asText().equals("server_interrupted");
                boolean awaitingDelivery=phase.equals("visible")&&task.has("reception_result")
                        &&!Set.of("confirmed","pending").contains(task.path("reception_delivery_status").asText());
                if(Set.of("visible","suggested","failed","superseded","review","cancelled").contains(phase)&&!transientReview&&!awaitingDelivery)return task;
            }
            Thread.sleep(25);
        }
        throw new AssertionError("unfinished "+request+": "+task);
    }
    static void noCustomerPreview(HarnessServer app,String label)throws Exception {
        JsonNode page=call(app,"GET","messages",null),status=call(app,"GET","analysis/status",null);
        check(page.path("local_visible").isEmpty(),label+": no local customer bubble");
        check(!status.path("reply").path("local_visible").asBoolean(),label+": no customer preview flag");
        check(status.path("sentence_stream").isNull()||status.path("sentence_stream").isMissingNode()
                ||status.path("sentence_stream").path("draft_text").asText().isBlank(),label+": no sentence preview");
    }
    static void suggestion(HarnessServer app,Fixture f,String request,int postsBefore,int sendsBefore)throws Exception {
        JsonNode task=settled(f.store,request);f.healthy();
        check(task.path("phase").asText().equals("suggested"),"HUMAN ends suggested: phase="+task.path("phase")+", reason="+task.path("reason_code")+", error="+task.path("analysis_error")+", store="+f.store);
        check(!task.has("sync_receipt")&&task.path("analysis_persistence_status").asText().equals("saved"),"suggestion saved without send receipt");
        check(f.posts.get()==postsBefore+1&&f.sends.get()==sendsBefore,"one full save and no automatic send");
        JsonNode panel=call(app,"GET","panel",null),status=call(app,"GET","analysis/status",null);
        check(panel.path("dynamics").path("recommended_script").asText().equals("建议-"+request),"sales panel reads saved current suggestion: "+panel);
        check(panel.path("dynamics").path("purchase_intent_score").asInt()==20
                &&panel.path("dynamics").path("current_round_score").isNumber(),"panel preserves intent and score");
        check(!status.path("reply").path("active").asBoolean(),"suggested has no typing state");
        noCustomerPreview(app,"suggested "+request);
        f.healthy();
    }

    static final class Fixture implements AutoCloseable {
        final Path temp=Files.createTempDirectory("unified-reception-");
        final Path store=temp.resolve("store.json"),auth=temp.resolve("auth.json"),receiptsPath=temp.resolve("receipts.json");
        final ObjectNode target=obj("repurchase_target_id","T","version_no",1,"core_product_id","P","cycle_product_id","P",
                "products",new JsonNode[]{obj("product_id","P","name","测试商品","specification","1瓶")});
        final ObjectNode profile=obj("profile_id","p1","customer_id","1","enterprise_id","5","version_no",1,"ended_at",null,
                "repurchase_target_id","T","target_snapshot",target,"orders",new JsonNode[0]);
        final ObjectNode ctx=obj("profile_id","p1","profile_version",1,"analysis_revision",0,"conversation_id","10","control_version",1,"through_message_key",null);
        final ObjectNode dynamics=obj("profile_id","p1","sync_context",ctx,"analysis_status","NOT_ANALYZED","repurchase_target",target,
                "initial_stage","LV1","current_stage","LV1","current_round_score",0,"customer_states",new String[0],"concern",null,
                "intent",null,"ai_action_suggestion",null,"recommended_script",null,"emotion_score",null,"purchase_intent_score",null,"predicted_repurchase_rate",null);
        final ArrayNode messages=JSON.createArrayNode();
        final AtomicInteger seq=new AtomicInteger(),control=new AtomicInteger(1),posts=new AtomicInteger(),sends=new AtomicInteger(),
                humanSends=new AtomicInteger(),switches=new AtomicInteger(),ruleCalls=new AtomicInteger(),replies=new AtomicInteger(),basicCalls=new AtomicInteger(),emotions=new AtomicInteger(),delivered=new AtomicInteger();
        final AtomicReference<String> mode=new AtomicReference<>("AUTO");
        final AtomicReference<Throwable> failure=new AtomicReference<>();
        final AtomicReference<JsonNode> lastRule=new AtomicReference<>();
        final Map<String,JsonNode> receipts=new java.util.concurrent.ConcurrentHashMap<>(),events=new java.util.concurrent.ConcurrentHashMap<>(),eventBodies=new java.util.concurrent.ConcurrentHashMap<>();
        final AtomicBoolean loseNextHandoffResponse=new AtomicBoolean();
        final AtomicReference<String> blockedEmotion=new AtomicReference<>(""),blockedReply=new AtomicReference<>("");
        final CountDownLatch emotionEntered=new CountDownLatch(1),releaseEmotion=new CountDownLatch(1),replyEntered=new CountDownLatch(1),releaseReply=new CountDownLatch(1);
        final HttpServer upstream=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        final java.util.concurrent.ExecutorService httpWorkers=java.util.concurrent.Executors.newCachedThreadPool();
        Fixture()throws Exception {
            dynamics.set("sync_context",ctx);upstream.setExecutor(httpWorkers);
            upstream.createContext("/",ex->{try {
                String path=ex.getRequestURI().getPath(),method=ex.getRequestMethod();
                JsonNode body=method.equals("GET")?obj():JSON.readTree(ex.getRequestBody()),data=obj();int status=200;
                synchronized(profile) {
                    if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5","name","员工");
                    else if(path.equals("/enterprise/current"))data=obj("enterprise_id","5");
                    else if(path.equals("/customer/1"))data=obj("customer_id","1","enterprise_id","5","conversation_id","10","current_profile_id","p1","diseases",new String[0]);
                    else if(path.equals("/conversation/10"))data=obj("conversation_id","10","customer_id","1","reception_mode",mode.get(),"control_version",control.get(),"last_message_seq",seq.get());
                    else if(path.equals("/conversation/reception/10")) {
                        check(body.path("expected_control_version").asInt()==control.get(),"manual control CAS");
                        String requested=body.path("reception_mode").asText();check(Set.of("AUTO","HUMAN").contains(requested),"canonical mode");
                        boolean changed=!mode.get().equals(requested);if(changed){mode.set(requested);control.incrementAndGet();switches.incrementAndGet();}
                        ctx.put("control_version",control.get());data=obj("reception_mode",mode.get(),"control_version",control.get(),"changed",changed);
                    } else if(path.equals("/conversation/human-reception/10")) {
                        ruleCalls.incrementAndGet();String key=body.path("event_key").asText();check(!key.isBlank()&&!body.path("rule_code").asText().isBlank(),"bound permanent rule key");
                        data=events.get(key);
                        if(data!=null)check(body.equals(eventBodies.get(key)),"handoff retry preserves original event and expected version");
                        if(data==null) {
                            check(body.path("expected_control_version").asInt()==control.get(),"rule control CAS");
                            boolean changed=!mode.get().equals("HUMAN");if(changed){mode.set("HUMAN");control.incrementAndGet();}
                            ctx.put("control_version",control.get());lastRule.set(body.deepCopy());
                            data=obj("reception_mode","HUMAN","control_version",control.get(),"changed",changed);events.put(key,data);eventBodies.put(key,body.deepCopy());
                        }
                        if(loseNextHandoffResponse.compareAndSet(true,false))status=503; // Commit succeeded; its response was lost.
                    } else if(path.equals("/customer-profile/p1")) {
                        if(method.equals("PATCH")) {
                            check(body.path("expected_version").equals(profile.path("version_no")),"summary CAS");
                            profile.set("emotion_summary",body.path("emotion_summary"));profile.put("version_no",profile.path("version_no").asInt()+1);ctx.set("profile_version",profile.path("version_no"));
                        }
                        data=profile.deepCopy();
                    } else if(path.equals("/conversation/messages/10")) {
                        ArrayNode reverse=JSON.createArrayNode();String query=ex.getRequestURI().getQuery();long before=Long.MAX_VALUE;
                        if(query!=null)for(String part:query.split("&"))if(part.startsWith("before_seq="))before=Long.parseLong(part.substring(11));
                        for(int i=messages.size()-1;i>=0;i--)if(messages.get(i).path("seq").asLong()<before)reverse.add(messages.get(i));
                        data=obj("items",reverse,"has_more",false);
                    } else if(path.equals("/conversation/message/sync")) {
                        String key=body.path("message_key").asText();data=receipts.get(key);
                        if(data==null) {
                            int sender=body.path("sender_type").asInt();
                            if(sender==3){check(mode.get().equals("AUTO"),"AI must never send in HUMAN");check(dynamics.path("analysis_status").asText().equals("READY"),"send only after full saved readback");sends.incrementAndGet();}
                            if(sender==2){check(mode.get().equals("HUMAN"),"human sender requires HUMAN");humanSends.incrementAndGet();}
                            int next=seq.incrementAndGet();messages.add(obj("conversation_id","10","message_id","m"+next,"message_key",key,"seq",next,
                                    "sender_type",sender,"sender_user_id",body.get("sender_user_id"),"message_type",1,"content",body.path("content"),"customer_profile_id","p1"));
                            ctx.put("through_message_key",key);dynamics.put("analysis_status","STALE");
                            data=obj("conversation_id","10","message_id","m"+next,"seq",next,"created",true,"customer_profile_id","p1");receipts.put(key,data);
                        }
                    } else if(path.equals("/customer/1/realtime-dynamics"))data=dynamics.deepCopy();
                    else if(path.equals("/customer/realtime-dynamics/1")) {
                        check(body.path("context").equals(ctx),"full analysis uses current post-handoff control and snapshot: "+body.path("context")+" vs "+ctx);
                        posts.incrementAndGet();body.path("analysis").fields().forEachRemaining(field->dynamics.set(field.getKey(),field.getValue()));
                        dynamics.set("initial_stage",body.path("stage_assessment").path("initial_stage"));dynamics.set("current_stage",body.path("stage_assessment").path("current_stage"));
                        ctx.put("analysis_revision",ctx.path("analysis_revision").asInt()+1);dynamics.put("analysis_revision",ctx.path("analysis_revision").asInt()).put("analysis_status","READY");
                        profile.set("analyzed_through_message_key",body.path("context").path("through_message_key"));
                        data=obj("request_id",body.path("request_id"),"profile_id","p1","profile_version",profile.path("version_no"),"analysis_revision",ctx.path("analysis_revision"),"analyzed_at","fixture-now");
                    } else if(path.contains("knowledge"))data=obj("items",new JsonNode[0],"total",0);
                    else throw new AssertionError("unexpected upstream "+method+" "+path);
                }
                byte[] bytes=obj("code",status,"data",status==200?data:obj("message","fixture response lost after commit")).toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);ex.sendResponseHeaders(status,bytes.length);ex.getResponseBody().write(bytes);
            }catch(Throwable error){failure.compareAndSet(null,error);ex.sendResponseHeaders(500,-1);}finally{ex.close();}});
            upstream.start();Files.writeString(auth,obj("base_url","http://127.0.0.1:"+upstream.getAddress().getPort()).toString());
        }
        void healthy(){check(failure.get()==null,"upstream fixture: "+failure.get());}
        HarnessServer app()throws Exception {
            BusinessGateway gateway=new BusinessGateway(auth,"fixture-token",receiptsPath);
            HarnessServer.ReplyRunner basic=(a,b,c,p)->{basicCalls.incrementAndGet();return obj("address",null,"gender",null,"phone",null,"diseases",new JsonNode[0]).toString();};
            HarnessServer.ReplyRunner emotion=(a,b,c,p)->{
                try {
                    emotions.incrementAndGet();String text=JSON.readTree(p.substring(p.indexOf('{'))).path("new_customer_message").asText();
                    if(c.equals(blockedEmotion.get())){emotionEntered.countDown();check(releaseEmotion.await(10,TimeUnit.SECONDS),"release emotion barrier");}
                    return obj("emotion_summary",obj("text",text.contains("气死")?"愤怒":"平静","evidence",text),"confidence",.9,"response_guidance","简短回应").toString();
                }catch(Exception e){throw new RuntimeException(e);}
            };
            HarnessServer.ReplyRunner purchase=(a,b,c,p)->{
                try{return obj("purchase_intent_score",20,"category","consultation","evidence",JSON.readTree(p.substring(p.indexOf('{'))).path("new_customer_message"),"response_guidance","回应").toString();}
                catch(Exception e){throw new RuntimeException(e);}
            };
            ConcernAnalysisAgent.Runner concern=input->obj("intent",obj("text","咨询","evidence",input.path("current_message").path("text")),"concerns",new JsonNode[0],"ai_action_suggestion",obj("text","简短回应","material_keys",new String[0])).toString();
            RoundScoreAgent.Runner score=input->obj("behaviors",new JsonNode[0],"upgrade_signals",new JsonNode[0],"downgrade_signals",new JsonNode[0]).toString();
            PythonReception.Runner reception=command->{
                String action=command.path("action").asText(),id=command.path("binding").path("request_id").asText();
                if(action.equals("reply_prepared")) {
                    replies.incrementAndGet();
                    if(id.equals(blockedReply.get())){replyEntered.countDown();check(releaseReply.await(10,TimeUnit.SECONDS),"release reply barrier");}
                }
                if(action.equals("delivered"))delivered.incrementAndGet();
                ObjectNode binding=command.path("binding").deepCopy();
                ObjectNode result=obj("engine","agentscope.sop.SOPEngine","sdk_version","2.0.9","version","reception-v1","binding",binding,
                        "sop_id","first_consultation","sop_version",1,"sop_run_id","fixture-run","run_state",obj("status","waiting","id","fixture-run"),"reply_result_version","plaintext-v1",
                        "projection",obj("optional_questions_used",0,"pending_question","duration"),"agent_state",obj("request",id),
                        "reply_text",action.equals("prepare")?null:"建议-"+id,"analysis",obj("fields",obj(),"optional_question",null));
                if(action.equals("prepare")) {
                    result.put("prepared_version","reception-prepare-v1").set("prepared_binding",binding.deepCopy());
                    result.put("prepared_context_hash","fixture-context-hash").put("prepared_saved_hash","fixture-saved-hash");
                }
                return result;
            };
            HarnessServer.ReplyRunner unused=(a,b,c,p)->{throw new AssertionError("Java reply must not run in Python SOP path");};
            return new HarnessServer(gateway,store,unused,emotion,purchase,concern,basic,score,reception);
        }
        @Override public void close(){releaseEmotion.countDown();releaseReply.countDown();upstream.stop(0);httpWorkers.shutdownNow();}
    }

    public static void main(String[] args)throws Exception {
        try(Fixture f=new Fixture()) {
            HarnessServer app=f.app();
            try {
                JsonNode initial=call(app,"GET","messages",null);
                check(initial.path("reception_mode").asText().equals("ai")&&f.mode.get().equals("AUTO")&&f.switches.get()==0,"reads preserve upstream AUTO without hidden HUMAN claim");
                call(app,"POST","customer-messages",send("normal","多少钱"));JsonNode task=settled(f.store,"normal");f.healthy();
                check(task.path("phase").asText().equals("visible")&&f.sends.get()==1&&f.mode.get().equals("AUTO")&&f.switches.get()==0,"ordinary AUTO saves and sends under AUTO: "+task);

                f.blockedEmotion.set("angry");int sends=f.sends.get(),posts=f.posts.get();ObjectNode angry=send("angry","气死我了，你们还没处理");
                JsonNode receipt=call(app,"POST","customer-messages",angry);
                try {
                    check(f.emotionEntered.await(5,TimeUnit.SECONDS),"slow emotion entered");
                    // The reply may already be generated or may wait; neither path can expose it before emotion settles.
                    noCustomerPreview(app,"pending emotion");check(f.sends.get()==sends,"slow emotion blocks automatic send");
                }finally{f.releaseEmotion.countDown();}
                suggestion(app,f,"angry",posts,sends);task=settled(f.store,"angry");
                check(f.mode.get().equals("HUMAN")&&f.ruleCalls.get()==1&&f.events.size()==1,"anger invokes one permanent upstream handoff");
                check(task.path("analysis_binding").path("business_control_version").asInt()==f.control.get(),"analysis frozen after handoff");
                check(task.path("emotion_analysis").path("request_id").asText().equals("angry")&&task.path("analysis_binding").path("request_id").asText().equals("angry"),"anger and analysis retain original message identity");
                JsonNode originalHandoff=task.path("handoff_event").deepCopy();
                JsonNode page=call(app,"GET","messages",null);check(page.path("reception_mode").asText().equals("human")&&page.path("control_version").asInt()==f.control.get(),"frontend reads authoritative HUMAN control");
                check(call(app,"POST","customer-messages",angry).equals(receipt)&&f.ruleCalls.get()==1,"duplicate anger request cannot switch twice");

                int replyCount=f.replies.get(),emotionCount=f.emotions.get();posts=f.posts.get();
                call(app,"POST","customer-messages",send("human-followup","现在进度怎么样"));suggestion(app,f,"human-followup",posts,sends);
                check(f.replies.get()==replyCount+1&&f.emotions.get()==emotionCount+1&&f.ruleCalls.get()==1,"HUMAN followup still analyzes and generates suggestion");
                int stablePosts=f.posts.get(),stableReplies=f.replies.get();
                for(int i=0;i<2;i++){call(app,"GET","snapshot",null);call(app,"GET","panel",null);call(app,"GET","analysis/status",null);}
                check(f.sends.get()==sends&&f.posts.get()==stablePosts&&f.replies.get()==stableReplies,"reads do not resend/reanalyze");
                app.shutdown();app=f.app();call(app,"POST","customer-messages",angry);
                check(f.sends.get()==sends&&f.ruleCalls.get()==1&&f.replies.get()==stableReplies,"restart and duplicate do not resend original suggestion");
                noCustomerPreview(app,"restart human");

                JsonNode control=call(app,"GET","messages",null);
                call(app,"PATCH","reception",obj("reception_mode","AUTO","expected_control_version",control.path("control_version"),"reason","销售恢复自动接待"));
                check(f.mode.get().equals("AUTO")&&call(app,"GET","messages",null).path("control_version").asInt()==f.control.get(),"manual AUTO writes upstream and reads same version");
                BusinessGateway restartedGateway=new BusinessGateway(f.auth,"fixture-token",f.receiptsPath);
                JsonNode replayedHandoff=restartedGateway.businessRuleHumanReception("1",originalHandoff);
                check(replayedHandoff.path("stale_event").asBoolean()&&f.mode.get().equals("AUTO")&&f.ruleCalls.get()==1,"old permanent handoff receipt cannot retake HUMAN after AUTO");
                try{call(app,"POST","reply/recover",obj("request_id","human-followup"));}catch(RuntimeException expected){}
                check(f.sends.get()==sends&&f.posts.get()==stablePosts&&f.replies.get()==stableReplies,"restoring AUTO cannot recover/send old HUMAN suggestion");
                call(app,"POST","customer-messages",send("resumed","谢谢，继续了解"));task=settled(f.store,"resumed");f.healthy();
                check(task.path("phase").asText().equals("visible")&&f.sends.get()==sends+1,"new customer message after AUTO sends normally");

                int manualPosts=f.posts.get();
                f.blockedReply.set("manual-race");call(app,"POST","customer-messages",send("manual-race","我再想想"));
                try {
                    check(f.replyEntered.await(5,TimeUnit.SECONDS),"reply entered before manual takeover");
                    control=call(app,"GET","messages",null);call(app,"PATCH","reception",obj("reception_mode","HUMAN","expected_control_version",control.path("control_version"),"reason","销售手动接待"));
                    noCustomerPreview(app,"manual takeover in flight");
                }finally{f.releaseReply.countDown();}
                suggestion(app,f,"manual-race",manualPosts,sends+1);
                task=settled(f.store,"manual-race");f.healthy();
                check(task.path("phase").asText().equals("suggested")&&task.path("analysis_persistence_status").asText().equals("saved")
                        &&!task.has("sync_receipt")&&f.sends.get()==sends+1,"manual takeover retains saved in-flight suggestion: "+task);
                noCustomerPreview(app,"settled manual takeover");
                control=call(app,"GET","messages",null);
                call(app,"POST","messages",obj("conversation_id","10","client_message_id","human-reply","text","我来为您处理",
                        "expected_control_version",control.path("control_version"),"expected_last_message_seq",control.path("last_message_seq")));
                check(f.humanSends.get()==1&&f.sends.get()==sends+1,"salesperson manually sends under HUMAN without AI auto-send");
                f.healthy();

                control=call(app,"GET","messages",null);
                call(app,"PATCH","reception",obj("reception_mode","AUTO","expected_control_version",control.path("control_version"),"reason","测试原事件恢复"));
                f.loseNextHandoffResponse.set(true);int pendingPosts=f.posts.get(),pendingSends=f.sends.get(),pendingRules=f.ruleCalls.get();
                call(app,"POST","customer-messages",send("handoff-recover","气死我了，请赶快处理"));
                task=settled(f.store,"handoff-recover");f.healthy();
                check(task.path("phase").asText().equals("suggested")&&task.path("reply_text").asText().equals("建议-handoff-recover"),"lost handoff response retains generated sales suggestion under authoritative HUMAN: "+task);
                check(task.path("handoff_status").asText().equals("pending")&&f.mode.get().equals("HUMAN")
                        &&f.ruleCalls.get()==pendingRules+1&&f.posts.get()==pendingPosts+1&&f.sends.get()==pendingSends,"upstream committed HUMAN; unconfirmed event remains pending while analysis and suggestion complete");
                JsonNode pendingEvent=task.path("handoff_event").deepCopy();int basicBefore=f.basicCalls.get(),emotionBefore=f.emotions.get();
                noCustomerPreview(app,"pending handoff recovery");
                try {call(app,"POST","reception/recover",obj("request_id","handoff-recover"));throw new AssertionError("new workflow suggestion replayed through historical review recovery");}
                catch(RuntimeException expected){}
                task=settled(f.store,"handoff-recover");
                check(task.path("handoff_event").equals(pendingEvent)&&task.path("handoff_status").asText().equals("pending"),"uncertain original handoff event is retained truthfully without fabricated confirmation");
                check(f.ruleCalls.get()==pendingRules+1&&f.basicCalls.get()==basicBefore&&f.emotions.get()==emotionBefore,"historical recovery never replays new workflow suggestion or model calls");
                check(task.path("analysis_binding").path("business_control_version").asInt()==f.control.get(),"suggestion uses authoritative current control version");
                System.out.println("UnifiedReceptionContractCheck passed: authoritative AUTO/HUMAN, anger handoff, saved sales-only suggestions, HUMAN followup, restart/read idempotency, in-flight manual takeover, and uncertain handoff isolated from generated answer.");
            }finally{app.shutdown();}
        }
    }
}
