package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.lang.reflect.InvocationTargetException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.atomic.AtomicReference;

/** Full-content diagnostics on success, malformed JSON and nested runner errors, without model/network calls. */
public final class EmotionDiagnosticsContractCheck {
    static final ObjectMapper JSON=new ObjectMapper();
    static void check(boolean value,String label){if(!value)throw new AssertionError(label);}
    static ObjectNode obj(Object... values){ObjectNode n=JSON.createObjectNode();for(int i=0;i<values.length;i+=2)n.set((String)values[i],JSON.valueToTree(values[i+1]));return n;}
    public static void main(String[] args)throws Exception {
        Path temp=Files.createTempDirectory("emotion-diagnostics-check-");
        Path auth=temp.resolve("auth.json");Files.writeString(auth,"{\"base_url\":\"http://127.0.0.1:1\"}");
        AtomicReference<String> mode=new AtomicReference<>("success");
        String current="虚构客户说我很焦虑，膝盖酸痛两个月了。";
        String raw=obj("emotion_summary",obj("text","焦虑","evidence","我很焦虑"),"confidence",0.9,"response_guidance","回应客户焦虑").toString();
        HarnessServer app=new HarnessServer(new BusinessGateway(auth,"fixture",temp.resolve("receipts.json")),temp.resolve("store.json"),
                (a,b,c,d)->"fixture reply",(a,b,c,d)->{
                    if(mode.get().equals("exception"))throw new IllegalStateException("完整外层错误",new IOException("完整根因：虚构模型传输失败"));
                    return mode.get().equals("invalid")?"原始错误JSON：完整输出":raw;
                });
        try {
            var stateField=HarnessServer.class.getDeclaredField("state");stateField.setAccessible(true);
            ObjectNode state=(ObjectNode)stateField.get(app);ObjectNode customer=(ObjectNode)state.path("customers").elements().next();
            String cid=customer.path("customer_id").asText(),conv=customer.path("conversation_id").asText();
            var analyze=HarnessServer.class.getDeclaredMethod("analyzeEmotion",String.class,String.class,String.class,String.class,String.class);analyze.setAccessible(true);
            String input=obj("prior_messages",new Object[]{obj("role","user","content","这是完整历史内容")},"new_customer_message",current).toString();
            for(String scenario:new String[]{"success","invalid","exception","input"}) {
                mode.set(scenario);String request="new-fixture-"+scenario;
                ObjectNode task=obj("request_id",request,"phase","processing");customer.withObject("jobs").set(request,task);
                Throwable thrown=null;
                try{analyze.invoke(app,cid,conv,request,current,scenario.equals("input")?"invalid input":input);}
                catch(InvocationTargetException failure){thrown=failure.getCause();}
                Path log=Path.of(task.path("emotion_diagnostics_ref").asText());check(Files.isRegularFile(log),scenario+" log reference persisted");
                var rows=Files.readAllLines(log).stream().map(line->{try{return JSON.readTree(line);}catch(Exception e){throw new RuntimeException(e);}}).toList();
                check(rows.stream().allMatch(r->r.path("request_id").asText().equals(request)&&r.path("conversation_id").asText().equals(conv)),"request/conversation bound");
                String full=Files.readString(log);check(full.contains(current),"full customer text is retained");
                if(scenario.equals("success")) {
                    check(thrown==null&&task.path("emotion_status").asText().equals("completed"),"successful analysis status");
                    check(task.path("emotion_raw").asText().equals(raw),"raw model output saved without truncation");
                    check(rows.stream().anyMatch(r->r.path("details").path("raw_output").asText().equals(raw)),"raw output retained in trace");
                    check(full.contains("这是完整历史内容"),"full history retained");
                    check(rows.stream().anyMatch(r->r.path("event").asText().equals("completed")),"completion event");
                } else {
                    check(thrown instanceof IOException,"original analysis failure surfaces");
                    JsonNode failure=task.path("emotion_failure");
                    check(task.path("emotion_status").asText().equals("failed")&&failure.path("stack_trace").asText().contains("Emotion"),"failure status and full stack saved");
                    String expected=scenario.equals("exception")?"model_stream":scenario.equals("input")?"input":"validation";
                    check(failure.path("stage").asText().equals(expected),"exact failed substage");
                    if(scenario.equals("exception"))check(failure.path("causes").size()==2&&full.contains("完整根因：虚构模型传输失败"),"nested exception messages preserved");
                    if(scenario.equals("invalid"))check(task.path("emotion_raw").asText().equals("原始错误JSON：完整输出"),"invalid raw output preserved");
                }
            }
            Path blocked=temp.resolve("not-a-directory");Files.writeString(blocked,"occupied");
            EmotionDiagnostics unavailable=new EmotionDiagnostics(blocked,cid,conv,"new-log-failure",null);
            unavailable.next("model_stream",obj());unavailable.failed(new IOException("original failure"));
            System.out.println("PASS full emotion input/history/raw output, exact substages, nested cause/stack, request binding, and logging-failure isolation");
        } finally{app.shutdown();}
    }
}
