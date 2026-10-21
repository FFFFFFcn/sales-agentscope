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
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/** Isolated business HTTP fixture and deterministic reply runner. No real customer or model write. */
public final class BusinessHarnessContractCheck {
    static final ObjectMapper JSON=new ObjectMapper();
    static ObjectNode obj(Object...values){ObjectNode n=JSON.createObjectNode();for(int i=0;i<values.length;i+=2)n.set((String)values[i],JSON.valueToTree(values[i+1]));return n;}
    static void check(boolean good,String label){if(!good)throw new AssertionError(label);}
    static JsonNode call(HarnessServer app,String method,String operation,JsonNode body)throws Exception{return app.dispatch(method,"/api/business/customers/1/"+operation,Map.of(),body==null?obj():body);}
    static JsonNode await(HarnessServer app,String phase)throws Exception{long end=System.nanoTime()+TimeUnit.SECONDS.toNanos(15);JsonNode last=null;while(System.nanoTime()<end){last=call(app,"GET","analysis/status",null);if(last.path("reply").path("phase").asText().equals(phase))return last;Thread.sleep(30);}throw new AssertionError("phase "+phase+" last="+last);}
    public static void main(String[] args)throws Exception {
        Path temp=Files.createTempDirectory("business-harness-check-");
        HttpServer upstream=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        AtomicReference<String> mode=new AtomicReference<>("AUTO");AtomicInteger version=new AtomicInteger(1), seq=new AtomicInteger(1), calls=new AtomicInteger(), patches=new AtomicInteger();
        ObjectNode emotionProfile=obj("profile_id","p1","customer_id","1","enterprise_id","5","version_no",1,"ended_at",null,"emotion_summary",obj("text",null,"evidence",null,"updated_at",null));
        AtomicInteger summaryPatches=new AtomicInteger();
        AtomicInteger basicPatches=new AtomicInteger();
        ObjectNode customerInfo=obj("customer_id","1","enterprise_id","5","conversation_id","10","current_profile_id","p1","is_demo",false,"diseases",new String[0]);
        AtomicBoolean rejectReply=new AtomicBoolean(),wrongConversation=new AtomicBoolean();
        AtomicReference<String> snapshotMutation=new AtomicReference<>("");AtomicReference<String> input=new AtomicReference<>();
        ArrayNode messages=JSON.createArrayNode();messages.add(obj("conversation_id","10","message_id","old","seq",1,"sender_type",1,"message_type",1,"content",obj("text","旧客户自述：我叫小林"),"sent_at","2026-10-01T00:00:00Z"));
        Map<String,JsonNode> syncReceipts=new java.util.concurrent.ConcurrentHashMap<>();
        Map<String,AtomicInteger> readCounts=new java.util.concurrent.ConcurrentHashMap<>();
        upstream.createContext("/",ex->{
            try {
                String path=ex.getRequestURI().getPath();JsonNode data=obj();int status=200;
                if(ex.getRequestMethod().equals("GET"))readCounts.computeIfAbsent(path,k->new AtomicInteger()).incrementAndGet();
                JsonNode body=ex.getRequestMethod().equals("GET")?obj():JSON.readTree(ex.getRequestBody());
                if(path.equals("/employee/me"))data=obj("user_id","2","enterprise_id","5","name","员工");
                else if(path.equals("/enterprise/current"))data=obj("enterprise_id","5","name","企业");
                else if(path.equals("/customer/1")) {
                    synchronized(customerInfo) {
                        if(ex.getRequestMethod().equals("PATCH")) {
                            check(body.size()==1&&body.has("mobile"),"basic info writes only this turn's phone");
                            customerInfo.set("mobile",body.get("mobile"));basicPatches.incrementAndGet();
                        }
                        data=customerInfo.deepCopy();
                    }
                }
                else if(path.equals("/customer-profile/p1")) {
                    if(ex.getRequestMethod().equals("PATCH")) {
                        check(body.size()==2&&body.has("emotion_summary"),"only summary patch");
                        if(body.path("expected_version").asInt()!=emotionProfile.path("version_no").asInt())status=409;
                        else {summaryPatches.incrementAndGet();ObjectNode summary=body.path("emotion_summary").deepCopy();summary.put("updated_at","fixture-"+summaryPatches.get());emotionProfile.set("emotion_summary",summary);emotionProfile.put("version_no",emotionProfile.path("version_no").asInt()+1);}
                    }
                    data=emotionProfile.deepCopy();
                    if(snapshotMutation.compareAndSet("profile",""))emotionProfile.put("version_no",emotionProfile.path("version_no").asInt()+1);
                }
                else if(path.equals("/conversation/10")) {
                    JsonNode latest=messages.isEmpty()?JSON.nullNode():messages.get(messages.size()-1);
                    data=obj("conversation_id","10","customer_id",wrongConversation.get()?"other":"1","reception_mode",mode.get(),"control_version",version.get(),"last_message_seq",seq.get(),
                            "current_profile",obj("profile_id","p1","stage_code","LV1"),"unread_count",1,
                            "latest_message",latest.isNull()?null:obj("preview",latest.path("content").path("text"),"sent_at",latest.path("sent_at"),"sender_type",latest.path("sender_type")));
                }
                else if(path.equals("/conversation/reception/10")) {
                    if(body.path("expected_control_version").asInt()!=version.get())status=409;
                    else {boolean changed=!mode.get().equals(body.path("reception_mode").asText());mode.set(body.path("reception_mode").asText());patches.incrementAndGet();
                        if(changed)version.incrementAndGet();data=obj("reception_mode",mode.get(),"control_version",version.get(),"changed",changed);}
                }
                else if(path.equals("/conversation/messages/10")){ArrayNode ordered=JSON.createArrayNode();synchronized(messages){for(int i=messages.size()-1;i>=0;i--)ordered.add(messages.get(i));}data=obj("items",ordered,"has_more",false);
                    if(snapshotMutation.compareAndSet("control",""))version.incrementAndGet();
                    if(snapshotMutation.compareAndSet("seq",""))seq.incrementAndGet();
                }
                else if(path.equals("/knowledge-base"))data=obj("items",JSON.createArrayNode(),"total",0);
                else if(path.equals("/customer/1/realtime-dynamics")) {
                    JsonNode latest=messages.get(messages.size()-1);
                    data=obj("profile_id","p1","sync_context",obj("profile_id","p1","profile_version",emotionProfile.path("version_no"),"analysis_revision",0,
                            "conversation_id","10","control_version",version.get(),"through_message_key",latest.path("message_key")),"analysis_status","NOT_ANALYZED",
                            "initial_stage","LV1","current_stage","LV1","current_round_score",0,"customer_states",new JsonNode[0],"concern",null,"intent",null,
                            "ai_action_suggestion",null,"recommended_script",null,"emotion_score",null,"purchase_intent_score",null,"predicted_repurchase_rate",null);
                }
                else if(path.equals("/conversation/message/sync")) {
                    int sender=body.path("sender_type").asInt();
                    if(sender==3&&rejectReply.get())status=503;
                    else {
                        String key=body.path("message_key").asText();data=syncReceipts.get(key);
                        if(data==null){int next=seq.incrementAndGet();String mid="m"+next;synchronized(messages){messages.add(obj("conversation_id","10","message_id",mid,"message_key",key,"seq",next,"sender_type",sender,"sender_user_id",body.get("sender_user_id"),"customer_profile_id",body.get("customer_profile_id"),"message_type",1,"content",body.path("content"),"sent_at",body.path("sent_at")));}data=obj("conversation_id","10","message_id",mid,"seq",next,"created",true,"customer_profile_id",body.get("customer_profile_id"));syncReceipts.put(key,data);}
                    }
                } else throw new AssertionError("unexpected "+path);
                byte[] bytes=obj("code",200,"data",data).toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);ex.sendResponseHeaders(status,bytes.length);ex.getResponseBody().write(bytes);
            } catch(Throwable error){error.printStackTrace();ex.sendResponseHeaders(500,-1);}finally{ex.close();}
        });upstream.start();
        Files.writeString(temp.resolve("auth.json"),obj("base_url","http://127.0.0.1:"+upstream.getAddress().getPort()).toString());
        BusinessGateway gateway=new BusinessGateway(temp.resolve("auth.json"),"fixture-token",temp.resolve("receipts.json"));
        AtomicReference<CountDownLatch> gate=new AtomicReference<>();CountDownLatch replyEntered=new CountDownLatch(1);
        java.util.concurrent.atomic.AtomicInteger emotionCalls=new java.util.concurrent.atomic.AtomicInteger();
        java.util.Set<String> emotionRequests=java.util.concurrent.ConcurrentHashMap.newKeySet();
        HarnessServer.ReplyRunner emotionRunner=(scope,conversation,request,prompt)->{
            emotionCalls.incrementAndGet();
            check(prompt.contains("new_customer_message")&&prompt.contains("我叫小林"),"emotion receives original history and current message");
            try {
                String current=JSON.readTree(prompt.substring(prompt.indexOf('{'))).path("new_customer_message").asText();
                emotionRequests.add(request);
                return obj("emotion_summary",obj("text","平静","evidence",current),"confidence",0.9,"response_guidance","自然回答").toString();
            }catch(Exception error){throw new RuntimeException(error);}
        };
        HarnessServer.ReplyRunner runner=(scope,conversation,request,prompt)->{check(emotionRequests.contains(request),"same request emotion completes before reply");calls.incrementAndGet();input.set(prompt);try{if(gate.get()!=null){replyEntered.countDown();gate.get().await(10,TimeUnit.SECONDS);}}catch(InterruptedException e){throw new RuntimeException(e);}return "小林，收到你的新消息。";};
        AtomicInteger purchaseCalls=new AtomicInteger(); AtomicBoolean invalidPurchase=new AtomicBoolean();
        AtomicReference<String> purchaseInput=new AtomicReference<>();
        HarnessServer.ReplyRunner purchaseRunner=(scope,conversation,request,prompt)->{
            purchaseCalls.incrementAndGet();purchaseInput.set(prompt);
            if(invalidPurchase.get())return "invalid analysis";
            check(prompt.contains("prior_messages")&&!prompt.contains("business_panel")&&!prompt.contains("knowledge"),"intent analyst receives necessary history without recommendation scores");
            try { String current=JSON.readTree(prompt.substring(prompt.indexOf('{'))).path("new_customer_message").asText();
                return obj("purchase_intent_score",20,"category","consultation","evidence",current,"response_guidance","回答当前问题").toString();
            }catch(Exception error){throw new RuntimeException(error);}
        };
        AtomicReference<String> basicInput=new AtomicReference<>();
        AtomicInteger basicCalls=new AtomicInteger(); AtomicBoolean invalidBasic=new AtomicBoolean();
        HarnessServer.ReplyRunner basicRunner=(scope,conversation,request,prompt)->{
            basicCalls.incrementAndGet();basicInput.set(prompt);
            check(!prompt.contains("business_panel")&&!prompt.contains("knowledge"),"basic information input excludes business analyses");
            if(invalidBasic.get())return "invalid basic analysis";
            try {String current=JSON.readTree(prompt.substring(prompt.indexOf('{'))).path("new_customer_message").asText();
                return obj("address",null,"gender",null,"phone",current.contains("138AB")?obj("value","138AB","status","asserted","evidence","我的电话是138AB"):null,"diseases",current.contains("腰痛")?new JsonNode[]{obj("value","腰痛","assertion","symptom","status","asserted","subject","self","evidence","最近腰痛")}:new JsonNode[0]).toString();
            }catch(Exception error){throw new RuntimeException(error);}
        };
        HarnessServer app=new HarnessServer(gateway,temp.resolve("store.json"),runner,emotionRunner,purchaseRunner,null,basicRunner);
        try {
            JsonNode snapshot=app.dispatch("GET","/api/business/customers/1/snapshot",Map.of("include_panel","true"),obj());
            check(snapshot.has("panel")&&snapshot.has("customer")&&snapshot.path("identity").path("user_id").asText().equals("2")
                    &&snapshot.path("messages").path("items").size()==1&&snapshot.path("analysis").path("conversation_id").asText().equals("10"),"combined snapshot contract and formal directory summary");
            for(String path:java.util.List.of("/employee/me","/customer/1","/conversation/10","/customer-profile/p1","/conversation/messages/10"))
                check(readCounts.get(path).get()==(path.equals("/employee/me")||path.equals("/conversation/messages/10")?1:2),"snapshot shares reads and independently rechecks boundaries for "+path);
            for(String mutation:java.util.List.of("control","seq","profile")) {
                snapshotMutation.set(mutation);
                try {call(app,"GET","snapshot",null);throw new AssertionError("snapshot hid an in-read "+mutation+" change");}
                catch(BusinessGateway.GatewayException expected){check(expected.status==409,"snapshot rejects changed "+mutation+" boundary");}
                finally {version.set(1);seq.set(1);emotionProfile.put("version_no",1);}
            }
            JsonNode minimal=call(app,"GET","snapshot",null);
            check(!minimal.has("panel")&&minimal.has("customer")&&minimal.path("messages").path("conversation_id").equals(minimal.path("analysis").path("conversation_id")),"snapshot without panel retains binding and summary");
            int entryMessagesBefore=readCounts.get("/conversation/messages/10").get(),entryProfileBefore=readCounts.get("/customer-profile/p1").get();
            JsonNode entry=call(app,"GET","directory-entry",null);
            check(readCounts.get("/conversation/messages/10").get()==entryMessagesBefore&&readCounts.get("/customer-profile/p1").get()==entryProfileBefore,"single row reuses the upstream conversation summary without extra message or profile reads");
            check(entry.path("customer").path("last_message").path("preview").asText().contains("小林")&&entry.path("identity").path("user_id").asText().equals("2"),"single row uses real latest message");
            check(call(app,"GET","messages",null).path("items").size()==1&&calls.get()==0&&patches.get()==0,"read old history does not run Harness or claim owner");
            wrongConversation.set(true);
            try { call(app,"GET","snapshot",null);throw new AssertionError("snapshot accepted a foreign customer conversation"); }
            catch(BusinessGateway.GatewayException expected){check(expected.status==502,"snapshot retains upstream conversation ownership checks");}
            finally {wrongConversation.set(false);}
            JsonNode first=obj("client_message_id","first","conversation_id","10","text","我叫小林，最近腰痛，我的电话是138AB");
            JsonNode receipt=call(app,"POST","customer-messages",first);JsonNode done=await(app,"visible");
            check(calls.get()==1&&patches.get()==0&&input.get().contains("我叫小林")&&input.get().contains("emotion_summary"),"new turn injects old history once and preserves upstream AUTO");
            check(done.path("reply").path("business_synced").asBoolean()&&done.path("analysis_revision").asInt()==0&&done.path("analyzed_through_seq").isNull(),"business delivery confirmed and analysis not invented");
            check(call(app,"POST","customer-messages",first).equals(receipt)&&calls.get()==1,"permanent duplicate receipt does not run model");
            JsonNode page=call(app,"GET","messages",null);check(page.path("items").size()==3&&page.path("reception_mode").asText().equals("ai")&&mode.get().equals("AUTO"),"both web pages use unified upstream AUTO");
            JsonNode ownedSnapshot=call(app,"GET","snapshot",null);
            check(ownedSnapshot.path("messages").path("reception_mode").asText().equals("ai")
                    &&ownedSnapshot.path("messages").path("business_reception_mode").asText().equals("ai"),"independent snapshot boundary checks preserve unified upstream controls");
            try{call(app,"POST","customer-messages",obj("client_message_id","first","conversation_id","10","text","changed"));throw new AssertionError("duplicate changed content");}catch(RuntimeException expected){}
            JsonNode saved=HarnessStateStore.read(temp.resolve("store.json"));
            JsonNode savedCustomer=saved.path("business_customers").elements().next();
            check(savedCustomer.path("jobs").path("first").path("emotion_analysis").path("request_id").asText().equals("first"),"emotion persisted on original request");
            check(savedCustomer.path("jobs").path("first").path("emotion_persistence_status").asText().equals("saved")&&summaryPatches.get()==1,"business summary saved before reply");
            check(done.path("emotion_classification").path("summary").path("text").asText().equals("平静"),"frontend reads API saved summary");
            check(emotionCalls.get()==1,"duplicate request does not analyze again");
            JsonNode intentTask=savedCustomer.path("jobs").path("first");
            check(purchaseCalls.get()==1&&intentTask.path("purchase_intent_analysis").path("request_id").asText().equals("first"),"intent analysis once per original request");
            check(intentTask.path("analysis_persistence_status").asText().equals("skipped")&&!intentTask.has("analysis_writeback_receipt"),"partial fixture analyses never fabricate a complete replacement save");
            check(basicCalls.get()==1&&intentTask.path("basic_info_status").asText().equals("completed")
                    &&intentTask.path("basic_info_persistence_status").asText().equals("saved")
                    &&basicPatches.get()==1&&customerInfo.path("mobile").asText().equals("138AB")
                    &&intentTask.path("basic_info_writeback_receipt").path("readback").path("mobile").asText().equals("138AB"),"basic candidate uses customer PATCH and independent confirmed readback");
            check(intentTask.path("basic_info_analysis").path("request_id").asText().equals("first")
                    &&intentTask.path("basic_info_binding").path("through_message_seq").asInt()==2
                    &&intentTask.path("basic_info_binding").path("input_sha256").asText().length()==64
                    &&JSON.readTree(input.get().substring(input.get().indexOf('{'))).path("analyses").path("basic_info").path("value").path("phone").path("value").asText().equals("138AB"),"basic original identity and current reply input");
            check(intentTask.path("basic_info_analysis").path("phone").size()==3
                    &&intentTask.path("basic_info_analysis").path("phone").path("value").asText().equals("138AB"),"malformed phone preserved end to end without kind");
            String basicQuery=intentTask.path("basic_info_query").asText();
            check(basicQuery.equals(basicInput.get()),"basic runner receives persisted exact query");
            check(basicQuery.equals(BasicInfoContext.query(intentTask.path("basic_info_input").toString(),intentTask.path("text").asText())),"basic input reconstructs exact query");
            check(java.util.HexFormat.of().formatHex(java.security.MessageDigest.getInstance("SHA-256")
                    .digest(basicQuery.getBytes(java.nio.charset.StandardCharsets.UTF_8)))
                    .equals(intentTask.path("basic_info_binding").path("input_sha256").asText()),"basic binding hashes exact query");
            JsonNode binding=intentTask.path("purchase_intent_binding");
            String query=intentTask.path("purchase_intent_query").asText();
            check(query.equals(purchaseInput.get()),"runner receives persisted exact query");
            String queryHash=java.util.HexFormat.of().formatHex(java.security.MessageDigest.getInstance("SHA-256")
                    .digest(query.getBytes(java.nio.charset.StandardCharsets.UTF_8)));
            check(queryHash.equals(binding.path("input_sha256").asText()),"binding hashes exact transmitted query");
            JsonNode analystInput=intentTask.path("purchase_intent_input");
            check(analystInput.size()==2&&analystInput.path("prior_messages").isArray()
                    &&analystInput.path("new_customer_message").isTextual(),"analyst input has only two declared fields");
            check(JSON.readTree(query.substring(query.indexOf('{'))).equals(analystInput),"persisted input matches transmitted JSON");
            for(JsonNode row:analystInput.path("prior_messages"))check(row.size()==2&&row.path("content").isTextual()
                    &&java.util.List.of("user","assistant").contains(row.path("role").asText()),"normalized history excludes business metadata");
            check(binding.path("customer_id").asText().equals("1")&&binding.path("profile_id").asText().equals("p1")
                    &&binding.path("conversation_id").asText().equals("10")&&binding.path("through_message_seq").asInt()==2
                    &&binding.path("through_message_key").asText().startsWith("harness-web-1-")&&binding.path("input_sha256").asText().length()==64,"intent original identity and input hash persisted");
            check(input.get().contains("purchase_intent_score")&&purchaseCalls.get()==calls.get(),"reply uses both analyses without duplicate calls");
            JsonNode logs=call(app,"GET","events",null);check(logs.path("items").size()>=4,"real host lifecycle journal");
            rejectReply.set(true);call(app,"POST","customer-messages",obj("client_message_id","failed-sync","conversation_id","10","text","下一句"));JsonNode failed=await(app,"failed");
            check(!failed.path("reply").path("business_synced").asBoolean()&&failed.path("reply").path("local_persisted").asBoolean()&&calls.get()==2,"sync failure preserves generated text without false delivery");
            app.shutdown();app=new HarnessServer(gateway,temp.resolve("store.json"),runner,emotionRunner,purchaseRunner,null,basicRunner);
            check(call(app,"POST","customer-messages",first).equals(receipt)&&calls.get()==2,"restart duplicate receipt retains no-model proof");
            rejectReply.set(false);
            call(app,"POST","customer-messages",obj("client_message_id","after-failed","conversation_id","10","text","继续回答"));await(app,"visible");
            check(calls.get()==3&&purchaseCalls.get()==3&&basicCalls.get()==3&&seq.get()==6,"new customer input proceeds after actual channel failure without replaying the old draft");
            gate.set(new CountDownLatch(1));
            call(app,"POST","customer-messages",obj("client_message_id","cancel","conversation_id","10","text","请回答"));check(replyEntered.await(5,TimeUnit.SECONDS),"reply runner entered before HUMAN takeover");
            JsonNode before=call(app,"GET","messages",null);call(app,"PATCH","reception",obj("reception_mode","HUMAN","expected_control_version",before.path("control_version"),"reason","测试接管"));gate.get().countDown();await(app,"suggested");
            check(seq.get()==7&&patches.get()==1&&mode.get().equals("HUMAN"),"human takeover retains suggestion without sending and keeps authoritative HUMAN");
            JsonNode humanPage=call(app,"GET","messages",null);call(app,"POST","messages",obj("client_message_id","human","text","销售回复","expected_control_version",humanPage.path("control_version"),"expected_last_message_seq",humanPage.path("last_message_seq")));
            check(call(app,"GET","messages",null).path("items").size()==8,"human webpage sends via same business store");
            JsonNode humanState=call(app,"GET","messages",null);
            call(app,"PATCH","reception",obj("reception_mode","AUTO","expected_control_version",humanState.path("control_version"),"reason","测试恢复本地AI"));
            invalidPurchase.set(true);int repliesBefore=calls.get();
            call(app,"POST","customer-messages",obj("client_message_id","invalid-intent","conversation_id","10","text","我不买了"));
            JsonNode invalid=await(app,"visible");
            JsonNode failureStore=HarnessStateStore.read(temp.resolve("store.json")).path("business_customers").elements().next().path("jobs").path("invalid-intent");
            check(calls.get()==repliesBefore+1&&failureStore.path("purchase_intent_status").asText().equals("failed")
                    &&failureStore.path("purchase_intent_raw").asText().equals("invalid analysis")&&failureStore.has("reply_text")
                    &&input.get().contains("invalid analysis"),"invalid intent retains public raw input while original customer reply proceeds");
            invalidPurchase.set(false);invalidBasic.set(true);int emotionBefore=emotionCalls.get();
            call(app,"POST","customer-messages",obj("client_message_id","invalid-basic","conversation_id","10","text","我妈有腰突"));await(app,"visible");
            JsonNode basicFailure=HarnessStateStore.read(temp.resolve("store.json")).path("business_customers").elements().next().path("jobs").path("invalid-basic");
            check(basicFailure.path("basic_info_status").asText().equals("failed")
                    &&basicFailure.path("basic_info_raw").asText().equals("invalid basic analysis")
                    &&basicFailure.has("reply_text")&&emotionCalls.get()==emotionBefore+1,"invalid auxiliary basic output is retained while valid reply continues");
            int basicBefore=basicCalls.get();call(app,"POST","customer-messages",obj("client_message_id","invalid-basic","conversation_id","10","text","我妈有腰突"));
            check(basicCalls.get()==basicBefore,"failed basic request is not automatically replayed");
            // A fresh business conversation receives a frontend-selected welcome before its first customer turn.
            synchronized(messages){messages.removeAll();}seq.set(0);mode.set("AUTO");version.incrementAndGet();invalidBasic.set(false);
            AtomicInteger welcomeModels=new AtomicInteger();AtomicReference<String> welcomePrompt=new AtomicReference<>();
            HarnessServer.ReplyRunner welcomeReply=(scope,conversation,request,prompt)->{welcomeModels.incrementAndGet();welcomePrompt.set(prompt);return "收到，您说的腰痛多久了？";};
            Path welcomeStore=temp.resolve("welcome-store.json");
            HarnessServer welcomeApp=new HarnessServer(gateway,welcomeStore,welcomeReply,emotionRunner,purchaseRunner,null,basicRunner);
            JsonNode welcomeBody=obj("conversation_id","10","client_message_id","welcome-create-10","text","您好，欢迎回来。您这次有什么想了解的？");
            try {
                mode.set("HUMAN");
                try{call(welcomeApp,"POST","welcome",welcomeBody);throw new AssertionError("human reception must reject welcome");}catch(RuntimeException expected){}
                check(seq.get()==0,"manual reception never receives a welcome");mode.set("AUTO");version.incrementAndGet();
                messages.add(obj("conversation_id","10","message_id","early-customer","seq",1,"sender_type",1,"message_type",1,"content",obj("text","客户先发言")));seq.set(1);
                try{call(welcomeApp,"POST","welcome",welcomeBody);throw new AssertionError("existing customer message must reject welcome");}catch(RuntimeException expected){}
                check(seq.get()==1,"early customer message prevents late welcome");messages.removeAll();seq.set(0);
                rejectReply.set(true);
                try{call(welcomeApp,"POST","welcome",welcomeBody);throw new AssertionError("welcome failure must surface");}catch(BusinessGateway.GatewayException expected){}
                check(seq.get()==0&&welcomeModels.get()==0,"failed welcome does not call models or invent a message");
                rejectReply.set(false);
                JsonNode welcomeReceipt=call(welcomeApp,"POST","welcome",welcomeBody);
                check(welcomeReceipt.path("source_kind").asText().equals("business_api")&&welcomeReceipt.path("seq").asInt()==1,"welcome has formal business receipt");
                check(call(welcomeApp,"POST","welcome",welcomeBody).equals(welcomeReceipt)&&seq.get()==1&&welcomeModels.get()==0,"welcome retry is permanently idempotent without model calls");
                try{call(welcomeApp,"POST","welcome",obj("conversation_id","10","client_message_id","other-welcome","text","另一条欢迎"));throw new AssertionError("second welcome must be rejected");}catch(RuntimeException expected){}
                welcomeApp.shutdown();welcomeApp=new HarnessServer(gateway,welcomeStore,welcomeReply,emotionRunner,purchaseRunner,null,basicRunner);
                check(call(welcomeApp,"POST","welcome",welcomeBody).equals(welcomeReceipt)&&seq.get()==1,"restart retains original welcome identity");
                call(welcomeApp,"POST","customer-messages",obj("client_message_id","after-welcome","conversation_id","10","text","我叫小林，最近腰痛，我的电话是138AB"));await(welcomeApp,"visible");
                check(welcomeModels.get()==1&&welcomePrompt.get().contains(welcomeBody.path("text").asText()),"first customer reply sees actual welcome in formal history");
                JsonNode welcomePage=call(welcomeApp,"GET","messages",null);
                check(welcomePage.path("items").size()==3&&welcomePage.path("reception_mode").asText().equals("ai"),"welcome, first customer message and Harness reply share business history");
            } finally {welcomeApp.shutdown();}
            System.out.println("BusinessHarnessContractCheck passed: business reply lifecycle, frontend welcome sync/retry/restart and first-reply context.");
        } finally {app.shutdown();upstream.stop(0);}
    }
}
