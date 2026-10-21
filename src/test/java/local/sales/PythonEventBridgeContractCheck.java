package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.List;
import java.util.Map;
import java.util.ArrayList;

/** Isolated event projection: no model, customer-message or business mutations. */
public final class PythonEventBridgeContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static ObjectNode obj(Object... pairs){ObjectNode n=JSON.createObjectNode();for(int i=0;i<pairs.length;i+=2)n.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));return n;}
    private static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    private static ObjectNode raw(String event,String stage,String at){return obj("version","reception-diagnostics-v1","source","python","event",event,"stage",stage,"at",at);}
    private static ObjectNode parent(int seq,String type,String at){return obj("seq",seq,"id","parent-"+seq,"customer_id","business-fixture","conversation_id","c","request_id","r","created_at",at,"observed_at",at,"source","host","type",type,"payload",obj());}
    private static List<ObjectNode> events(EventJournal journal,String cid,String conversation,String request) {
        List<ObjectNode> rows=new ArrayList<>();journal.forEachRequestEvent(cid,conversation,request,rows::add);return rows;
    }
    private static ObjectNode reviewRaw(ObjectNode command,int sequence,String event,String stage,String at) {
        ObjectNode row=raw(event,stage,at).put("invocation_id","review-"+command.path("action").asText())
                .put("sequence",sequence).put("action",command.path("action").asText());
        row.set("binding",command.path("binding").deepCopy());return row;
    }
    private static void reviewStages(Path root)throws Exception {
        for(String action:List.of("reply","reply_prepared")) {
            String request="review-"+action;
            Path directory=root.resolve(request);Files.createDirectories(directory);
            ObjectNode start=parent(1,"PYTHON_RECEPTION_STARTED","2026-10-15T06:53:00Z").put("request_id",request);
            ObjectNode end=parent(2,"PYTHON_RECEPTION_COMPLETED","2026-10-15T06:53:02Z").put("request_id",request);
            Files.writeString(directory.resolve("business-fixture.jsonl"),start+"\n"+end+"\n");
            EventJournal journal=new EventJournal(directory,"private-key");
            ObjectNode command=obj("action",action,"binding",obj("scope","business-fixture","conversation_id","c","request_id",request,"through_seq",1));
            PythonEventBridge bridge=PythonEventBridge.live(journal,"business-fixture","c",request,command,start);
            List<ObjectNode> diagnostics=List.of(
                    reviewRaw(command,1,"stage_started","reply_review","2026-10-15T06:53:00.1Z").put("reply_text","private-review-body"),
                    reviewRaw(command,2,"stage_started","reply_review_model","2026-10-15T06:53:00.2Z"),
                    reviewRaw(command,3,"stage_completed","reply_review_model","2026-10-15T06:53:00.4Z").put("duration_ms",200),
                    reviewRaw(command,4,"stage_completed","reply_review","2026-10-15T06:53:00.5Z").put("duration_ms",400),
                    reviewRaw(command,5,"stage_started","reply_review","2026-10-15T06:53:00.6Z"),
                    reviewRaw(command,6,"stage_started","reply_review_model","2026-10-15T06:53:00.7Z"),
                    reviewRaw(command,7,"stage_failed","reply_review_model","2026-10-15T06:53:00.8Z").put("duration_ms",100).put("error_type","TimeoutError"),
                    reviewRaw(command,8,"stage_failed","reply_review","2026-10-15T06:53:00.9Z").put("duration_ms",300).put("error_type","TimeoutError"));
            bridge.accept(diagnostics.getFirst());
            List<ObjectNode> running=events(journal,"business-fixture","c",request);
            check(running.size()==3&&running.getLast().path("payload").path("state").asText().equals("running"),"review start is visible before completion: "+action);
            check(running.getLast().path("payload").path("name").asText().equals("reception_reply_review"),"total review stage has its own node");
            for(int i=1;i<diagnostics.size();i++)bridge.accept(diagnostics.get(i));
            List<ObjectNode> rows=events(journal,"business-fixture","c",request);
            check(rows.size()==10,"only actual review and model lifecycle events are projected: "+action);
            check(rows.get(3).path("payload").path("name").asText().equals("reception_reply_review_model"),"model stage has its own node");
            check(!rows.get(2).path("payload").path("node_id").equals(rows.get(3).path("payload").path("node_id")),"review and model stages do not merge");
            check(rows.get(4).path("payload").path("duration_ms").asInt()==200&&rows.get(5).path("payload").path("duration_ms").asInt()==400,"model and total durations stay distinct");
            check(rows.get(8).path("type").asText().equals("PYTHON_AGENT_FAILED")&&rows.get(9).path("payload").path("error_type").asText().equals("TimeoutError"),"review failure is retained independently of reply outcome");
            check(rows.stream().skip(2).allMatch(row->row.path("payload").path("parent_event_id").asText().equals(start.path("id").asText())),"review nodes retain their exact reception parent");
            ObjectNode foreign=reviewRaw(command,99,"stage_started","reply_review_model","2026-10-15T06:53:01Z");
            foreign.withObject("binding").put("request_id","other");bridge.accept(foreign);
            bridge.accept(reviewRaw(command,100,"stage_started","unregistered_review","2026-10-15T06:53:01Z"));
            bridge.accept(reviewRaw(command,101,"model_call_started","reply_review_model","2026-10-15T06:53:01Z"));
            check(events(journal,"business-fixture","c",request).size()==10,"foreign and unregistered review events remain excluded");
            Path diagnostic=Path.of(PythonReception.diagnosticReference(command));
            StringBuilder lines=new StringBuilder();for(ObjectNode row:diagnostics)lines.append(row).append('\n');Files.writeString(diagnostic,lines);
            String before=Files.readString(directory.resolve("business-fixture.jsonl"));
            PythonEventBridge.recover(new EventJournal(directory,"private-key"),"business-fixture","c",request,
                    obj("reception_input",command,"reception_result",obj("binding",command.path("binding"))));
            check(before.equals(Files.readString(directory.resolve("business-fixture.jsonl"))),"review recovery remains idempotent: "+action);
            check(!before.contains("private-review-body"),"review output is absent from shared lifecycle logs");
        }
        EventJournal journal=new EventJournal(root.resolve("review-prepare"),"private-key");
        ObjectNode command=obj("action","prepare","binding",obj("scope","business-fixture","conversation_id","c","request_id","r"));
        PythonEventBridge bridge=PythonEventBridge.live(journal,"business-fixture","c","r",command,parent(1,"PYTHON_INTAKE_STARTED","2026-10-15T06:53:00Z"));
        for(String stage:List.of("reply_review","reply_review_model"))
            bridge.accept(reviewRaw(command,1,"stage_started",stage,"2026-10-15T06:53:00.1Z"));
        check(events(journal,"business-fixture","c","r").isEmpty(),"prepare never displays review work that belongs to a reply");
    }
    public static void main(String[] args)throws Exception {
        Path root=Files.createTempDirectory("python-events-");String prior=System.getProperty("sales.reception.diagnostics");
        try {
            System.setProperty("sales.reception.diagnostics",root.resolve("diagnostics").toString());
            Path events=root.resolve("events");Files.createDirectories(events);
            ObjectNode start=parent(1,"PYTHON_INTAKE_STARTED","2026-10-15T06:53:00Z"),end=parent(2,"PYTHON_INTAKE_COMPLETED","2026-10-15T06:53:02Z");
            Files.writeString(events.resolve("business-fixture.jsonl"),start+"\n"+end+"\n");
            EventJournal journal=new EventJournal(events,"private-key");
            ObjectNode command=obj("action","prepare","binding",obj("scope","business-fixture","conversation_id","c","request_id","r","through_seq",1),"sop_id","first_consultation");
            Path diagnostic=Path.of(PythonReception.diagnosticReference(command));Files.createDirectories(diagnostic.getParent());
            ObjectNode a=raw("stage_started","analysis","2026-10-15T06:53:00.1Z"),b=raw("stage_completed","analysis","2026-10-15T06:53:01Z").put("duration_ms",900);
            a.put("prompt","private-customer-text").put("api_key","private-key");
            Files.writeString(diagnostic,a+"\n"+b+"\n");
            ObjectNode result=obj("binding",command.path("binding"),"sop_id","first_consultation","events",List.of(
                obj("id","sop-start","created_at","2026-10-15T06:53:01.1Z","name","SOP_STEP_STARTED","value",obj("step","six_field_intake","attempt",1)),
                obj("id","sop-end","created_at","2026-10-15T06:53:01.100027Z","name","SOP_STEP_ENDED","value",obj("step","six_field_intake","phase","awaiting"))));
            ObjectNode task=obj("reception_prepare_input",command,"reception_prepare_result",result);
            PythonEventBridge.recover(journal,"business-fixture","c","r",task);
            List<ObjectNode> rows=events(journal,"business-fixture","c","r");check(rows.size()==6,"legacy actual agent and SOP events imported");
            check(rows.get(2).path("created_at").asText().equals("2026-10-15T06:53:00.100Z"),"execution time retained, not import time");
            check(rows.get(2).path("payload").path("parent_event_id").asText().equals("parent-1"),"parent exact identity");
            check(rows.get(3).path("payload").path("duration_ms").asInt()==900,"monotonic agent duration retained");
            check(rows.get(5).path("payload").path("state").asText().equals("awaiting"),"SOP awaiting is not completion");
            check(Math.abs(rows.get(5).path("payload").path("duration_ms").asDouble()-.027)<.000001,"native SOP sub-millisecond elapsed retained");
            String bytes=Files.readString(events.resolve("business-fixture.jsonl"));
            PythonEventBridge.recover(journal,"business-fixture","c","r",task);
            EventJournal restored=new EventJournal(events,"private-key");PythonEventBridge.recover(restored,"business-fixture","c","r",task);
            check(bytes.equals(Files.readString(events.resolve("business-fixture.jsonl"))),"backfill and process restart are idempotent");
            PythonEventBridge.recover(restored,"business-fixture","wrong","r",task);
            check(events(restored,"business-fixture","wrong","r").isEmpty(),"foreign conversation cannot be imported");
            ObjectNode jobs=obj("r",obj("request_id","r","created_at",start.path("created_at"),"phase","visible","completed_at",end.path("created_at")));
            JsonNode page=restored.page("business-fixture","c","r",0,3,jobs);check(page.path("has_more").asBoolean()&&page.path("next_after_seq").asInt()==3,"append cursor is stable across historical times");
            restored.page("business-fixture","c","r",3,100,jobs);check(bytes.equals(Files.readString(events.resolve("business-fixture.jsonl"))),"event reads never write or replay");
            PythonEventBridge live=PythonEventBridge.live(restored,"business-fixture","c","r",command,start);
            ObjectNode liveStart=raw("stage_started","analysis","2026-10-15T06:53:00.2Z").put("invocation_id","live").put("sequence",1);
            liveStart.set("binding",command.path("binding"));liveStart.put("action","prepare");live.accept(liveStart);
            check(events(restored,"business-fixture","c","r").getLast().path("type").asText().equals("PYTHON_AGENT_STARTED"),"running state is visible before process exit");
            ObjectNode foreign=liveStart.deepCopy();foreign.put("event","stage_completed").put("sequence",2);foreign.withObject("binding").put("request_id","other");live.accept(foreign);
            check(events(restored,"business-fixture","c","r").size()==7,"foreign request rejected");
            live.accept(obj("version","reception-diagnostics-v1","source","java","event","process_exited","exit_code",77,"at","2026-10-15T06:53:01.2Z"));
            check(events(restored,"business-fixture","c","r").getLast().path("type").asText().equals("PYTHON_AGENT_FAILED"),"nonzero process exit closes active node as failed");
            Path streaming=root.resolve("stream.jsonl");String one=a+"\n",two=b.toString();Files.writeString(streaming,one+two.substring(0,two.length()/2));List<ObjectNode> observed=new ArrayList<>();
            long cursor=PythonReception.drain(streaming,0,observed::add);check(observed.size()==1,"partial lines are withheld during execution");
            Files.writeString(streaming,two.substring(two.length()/2)+"\n",StandardOpenOption.APPEND);
            long finalCursor=PythonReception.drain(streaming,cursor,observed::add);PythonReception.drain(streaming,finalCursor,observed::add);check(observed.size()==2,"incremental tail emits each complete record once");
            check(!Files.readString(events.resolve("business-fixture.jsonl")).contains("private-customer-text")&&!Files.readString(events.resolve("business-fixture.jsonl")).contains("private-key"),"content and credentials never enter Python event projection");
            reviewStages(root);
            System.out.println("PythonEventBridgeContractCheck passed: exact request/parent, running/failure, native awaiting/duration, review/model lifecycle and recovery, historical timing, restart dedup, pagination, partial-line tail, read-only GET, content allowlist.");
        } finally {
            if(prior==null)System.clearProperty("sales.reception.diagnostics");else System.setProperty("sales.reception.diagnostics",prior);
            try(var files=Files.walk(root)){for(Path p:files.sorted(java.util.Comparator.reverseOrder()).toList())Files.deleteIfExists(p);}
        }
    }
}
