package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.HashMap;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Consumer;

/** Content-free Python lifecycle projection. Never invokes a model, replays a SOP, or changes business state. */
final class PythonEventBridge implements Consumer<ObjectNode> {
    private static final ObjectMapper JSON=new ObjectMapper();
    private final EventJournal journal;
    private final String owner,conversation,request,action,parentId;
    private final JsonNode binding;
    private final Instant from,until;
    private final boolean imported;
    private final Map<String,String> active=new HashMap<>();
    private final Map<String,Instant> started=new HashMap<>();
    private final Set<String> ended=new java.util.HashSet<>();
    private long line,process;
    private PythonEventBridge(EventJournal journal,String owner,String conversation,String request,ObjectNode command,
                              JsonNode parent,Instant until,boolean imported) {
        this.journal=journal;this.owner=owner;this.conversation=conversation;this.request=request;
        this.binding=command.path("binding");this.action=command.path("action").asText();
        if(!owner.equals(binding.path("scope").asText())||!conversation.equals(binding.path("conversation_id").asText())
                ||!request.equals(binding.path("request_id").asText()))throw new IllegalArgumentException("python_event_binding_mismatch");
        this.parentId=parent.path("id").asText();this.from=timestamp(parent.path("created_at").asText(),false);
        this.until=until;this.imported=imported;
        if(parentId.isBlank()||from==null)throw new IllegalArgumentException("python_event_parent_missing");
    }
    static PythonEventBridge live(EventJournal journal,String owner,String conversation,String request,ObjectNode command,JsonNode parent) {
        return new PythonEventBridge(journal,owner,conversation,request,command,parent,null,false);
    }
    private static String hash(String value) {
        try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(java.nio.charset.StandardCharsets.UTF_8)));}
        catch(java.security.NoSuchAlgorithmException impossible){throw new IllegalStateException(impossible);}
    }
    private static Instant timestamp(String value,boolean nativeLocal) {
        try{return OffsetDateTime.parse(value).toInstant();}catch(Exception ignored){}
        if(nativeLocal)try{return LocalDateTime.parse(value).atZone(ZoneId.systemDefault()).toInstant();}catch(Exception ignored){}
        return null;
    }
    private static boolean identifier(String value){return value.matches("[A-Za-z0-9_-]{1,128}");}
    @Override public void accept(ObjectNode raw) {
        line++;
        if(raw.path("event").asText().equals("process_started"))process=line;
        if(!raw.path("version").asText().equals("reception-diagnostics-v1"))return;
        if(raw.has("binding")&&(!raw.path("binding").path("scope").equals(binding.path("scope"))
                ||!raw.path("binding").path("conversation_id").equals(binding.path("conversation_id"))
                ||!raw.path("binding").path("request_id").equals(binding.path("request_id"))||!action.equals(raw.path("action").asText())))return;
        Instant at=timestamp(raw.path("at").asText(),false);
        if(at==null||at.isBefore(from)||until!=null&&at.isAfter(until))return;
        String stage=raw.path("stage").asText(),event=raw.path("event").asText();
        if(raw.path("source").asText().equals("java")) {
            if(event.equals("process_timeout")||event.equals("process_interrupted")||event.equals("process_exited")&&raw.has("exit_code")&&raw.path("exit_code").asInt()!=0)
                failOpen(at,event.equals("process_timeout")?"ProcessTimeout":event.equals("process_interrupted")?"ProcessInterrupted":"ProcessFailed");
            return;
        }
        if(!raw.path("source").asText().equals("python"))return;
        if(stage.equals("sop_advance")&&event.equals("stage_failed")){failOpen(at,"SopAdvanceFailed");return;}
        String name,kind,type,key;
        if(Set.of("analysis","reply","reply_review","reply_review_model").contains(stage)&&Set.of("stage_started","stage_completed","stage_failed").contains(event)) {
            if(stage.equals("analysis")&&action.equals("reply_prepared")||!stage.equals("analysis")&&action.equals("prepare"))return;
            name="reception_"+stage;kind="agent";
            type="PYTHON_AGENT_"+event.substring(6).toUpperCase(java.util.Locale.ROOT);
            key="agent:"+name+":"+raw.path("invocation_id").asText("legacy-"+process);
        } else if(Set.of("sop_step_started","sop_step_ended").contains(event)) {
            if(action.equals("reply_prepared"))return;
            name=raw.path("step").asText();if(!identifier(name))return;kind="sop_step";
            String phase=raw.path("state").asText();
            type=event.equals("sop_step_started")?"SOP_STEP_STARTED":Set.of("failed","error").contains(phase)?"SOP_STEP_FAILED":"SOP_STEP_COMPLETED";
            key="sop:"+name;
        } else return;
        boolean beginning=type.endsWith("_STARTED");
        String token=identifier(raw.path("sdk_event_id").asText())?"sdk:"+raw.path("sdk_event_id").asText():
                raw.has("invocation_id")?raw.path("invocation_id").asText()+":"+raw.path("sequence").asText():"line:"+line;
        if(beginning){active.put(key,parentId+":"+hash(key+"|"+token).substring(0,24));started.put(key,at);}
        // An orphan terminal is shown as incomplete; no synthetic start or invented elapsed time.
        String node=active.getOrDefault(key,parentId+":orphan:"+hash(key).substring(0,16));
        ObjectNode payload=JSON.createObjectNode().put("node_id",node).put("parent_event_id",parentId).put("node_kind",kind).put("name",name).put("imported",imported);
        String state=raw.path("state").asText(beginning?"running":type.endsWith("_FAILED")?"failed":"completed");
        if(Set.of("running","awaiting","completed","failed","skipped","cancelled").contains(state))payload.put("state",state);
        if(!beginning) {
            if(raw.path("duration_ms").isNumber()&&raw.path("duration_ms").asDouble()>=0)payload.set("duration_ms",raw.path("duration_ms"));
            else if(started.containsKey(key)&&!at.isBefore(started.get(key)))payload.put("duration_ms",java.time.Duration.between(started.get(key),at).toNanos()/1_000_000.0);
        }
        if(identifier(raw.path("sop_id").asText()))payload.put("sop_id",raw.path("sop_id").asText());
        if(identifier(raw.path("error_type").asText()))payload.put("error_type",raw.path("error_type").asText());
        journal.python(owner,conversation,request,"python-"+hash(parentId+"|"+token),at.toString(),type,name,payload);
        if(!beginning)ended.add(node);
    }
    private void failOpen(Instant at,String error) {
        for(var entry:active.entrySet()) {
            String key=entry.getKey(),node=entry.getValue();if(ended.contains(node))continue;
            String[] parts=key.split(":");String name=parts[1],kind=parts[0].equals("agent")?"agent":"sop_step";
            ObjectNode payload=JSON.createObjectNode().put("node_id",node).put("parent_event_id",parentId).put("node_kind",kind)
                .put("name",name).put("state","failed").put("error_type",error).put("imported",imported);
            Instant start=started.get(key);if(start!=null&&!at.isBefore(start))payload.put("duration_ms",java.time.Duration.between(start,at).toNanos()/1_000_000.0);
            journal.python(owner,conversation,request,"python-"+hash(node+"|"+error+"|"+at),at.toString(),kind.equals("agent")?"PYTHON_AGENT_FAILED":"SOP_STEP_FAILED",name,payload);
            ended.add(node);
        }
    }
    /** Startup-only backfill from exact request inputs and existing files. Event GET remains read-only. */
    static void recover(EventJournal journal,String owner,String conversation,String request,JsonNode task) {
        List<String> inputs=List.of("reception_prepare_input","reception_input");
        String[] parentTypes={"PYTHON_INTAKE","PYTHON_RECEPTION"};
        ObjectNode[] parents=new ObjectNode[2];Instant[] ends=new Instant[2];boolean[] closed=new boolean[2];
        journal.forEachRequestEvent(owner,conversation,request,row->{
            String type=row.path("type").asText();
            for(int i=0;i<inputs.size();i++) {
                if(closed[i]||!task.path(inputs.get(i)).isObject())continue;
                if(type.equals(parentTypes[i]+"_STARTED"))parents[i]=row;
                if(parents[i]!=null&&Set.of(parentTypes[i]+"_COMPLETED",parentTypes[i]+"_FAILED","RUN_FAILED","SERVER_INTERRUPTED").contains(type)) {
                    ends[i]=timestamp(row.path("created_at").asText(),false);closed[i]=true;
                }
            }
        });
        for(int i=0;i<inputs.size();i++) {
            String input=inputs.get(i);
            JsonNode command=task.path(input);if(!command.isObject())continue;
            JsonNode parent=parents[i];Instant end=ends[i];
            if(parent==null)continue;
            try {
                PythonEventBridge bridge=new PythonEventBridge(journal,owner,conversation,request,(ObjectNode)command,parent,end,true);
                Path file=Path.of(PythonReception.diagnosticReference((ObjectNode)command));
                if(Files.isRegularFile(file)&&Files.size(file)<=8_000_000) {
                    try(var reader=Files.newBufferedReader(file)) {
                        String text;while((text=reader.readLine())!=null)try {JsonNode raw=JSON.readTree(text);if(raw instanceof ObjectNode object)bridge.accept(object);}catch(IOException ignored){}
                    }
                }
                JsonNode result=task.path(input.equals("reception_prepare_input")?"reception_prepare_result":"reception_result");
                if(!result.path("binding").equals(command.path("binding")))continue;
                // Legacy native SOP timestamps use the host timezone. Keep only events within the recorded parent window.
                for(JsonNode row:result.path("events")) {
                    String name=row.path("name").asText();if(!Set.of("SOP_STEP_STARTED","SOP_STEP_ENDED").contains(name))continue;
                    Instant at=timestamp(row.path("created_at").asText(),true);if(at==null)continue;
                    ObjectNode raw=JSON.createObjectNode().put("version","reception-diagnostics-v1").put("source","python").put("at",at.toString())
                        .put("event",name.equals("SOP_STEP_STARTED")?"sop_step_started":"sop_step_ended").put("stage","sop_step")
                        .put("step",row.path("value").path("step").asText()).put("state",row.path("value").path("phase").asText("running"))
                        .put("sdk_event_id",row.path("id").asText()).put("sop_id",result.path("sop_id").asText());
                    bridge.accept(raw);
                }
            }catch(IOException|IllegalArgumentException ignored){System.err.println("Python event recovery skipped invalid diagnostic record");}
        }
    }
}
