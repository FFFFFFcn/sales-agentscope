package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;

/** Pure streaming fixtures; no network, model, real state directory or persisted customer data. */
public final class RuntimeProjectionStreamingContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static ObjectNode obj(Object... pairs) {
        ObjectNode result=JSON.createObjectNode();
        for(int i=0;i<pairs.length;i+=2)result.set((String)pairs[i],JSON.valueToTree(pairs[i+1]));
        return result;
    }
    private static void check(boolean value,String message) {if(!value)throw new AssertionError(message);}
    private static ObjectNode event(String type,int sequence) {
        return obj("id","event-"+sequence,"source","host","seq",sequence,"type",type,
                "customer_id","business-fixture","conversation_id","conversation","request_id","request",
                "created_at","2026-10-20T01:00:00Z","payload",obj());
    }
    private static JsonNode step(ArrayNode steps,String id) {
        for(JsonNode step:steps)if(step.path("id").asText().equals(id))return step;
        throw new AssertionError("missing step "+id);
    }
    public static void main(String[] args) {
        ObjectNode customer=obj("scope","fixture","reception_mode","AI");
        ObjectNode binding=obj("customer_id","customer","conversation_id","conversation","profile_id","profile",
                "request_id","request","through_message_seq",1,"through_message_key","message-1");
        ObjectNode task=obj("request_id","request","phase","processing","through_seq",1,"analysis_binding",binding);
        ObjectNode current=obj();
        List<ObjectNode> events=new ArrayList<>();
        events.add(event("REQUEST_ACCEPTED",1));
        events.add(event("BASIC_INFO_FAILED",2));
        ObjectNode retry=event("RUN_AUTO_RETRY_SCHEDULED",3);
        retry.withObject("payload").put("stage","basic_info_error");events.add(retry);
        events.add(event("BASIC_INFO_STARTED",4));
        for(String analyst:List.of("BASIC_INFO","EMOTION","PURCHASE_INTENT","CONCERN","ROUND_SCORE"))
            events.add(event(analyst+"_COMPLETED",events.size()+1));
        events.add(event("PYTHON_INTAKE_STARTED",10));
        events.add(event("PYTHON_INTAKE_COMPLETED",11));
        events.add(event("PYTHON_RECEPTION_COMPLETED",12));
        ArrayNode ordered=WorkSummary.runtimeSteps(customer,task,binding,current,events);
        check(step(ordered,"analysis").path("status").asText().equals("completed"),"joined branches complete after retry and reception");
        check(step(ordered,"summary").path("status").asText().equals("pending"),"branch completion does not invent a save receipt");
        List<ObjectNode> reversed=new ArrayList<>(events);Collections.reverse(reversed);
        check(ordered.equals(WorkSummary.runtimeSteps(customer,task,binding,current,reversed)),"arbitrary List order retains sequence semantics");
        AtomicInteger sourceReads=new AtomicInteger();
        WorkSummary.EventSource onePass=consumer -> {
            check(sourceReads.incrementAndGet()==1,"stream source must be consumed once");
            events.forEach(consumer);
        };
        check(ordered.equals(WorkSummary.runtimeSteps(customer,task,binding,current,onePass)),"stream and List projections match");

        ObjectNode wrongBinding=event("BASIC_INFO_FAILED",99);
        wrongBinding.withObject("payload").set("binding",obj("request_id","foreign","conversation_id","conversation"));
        ObjectNode wrongAnalysis=event("BASIC_INFO_FAILED",100);
        wrongAnalysis.withObject("payload").set("basic_info_analysis",obj("request_id","foreign"));
        ObjectNode wrongOwner=event("BASIC_INFO_FAILED",101);wrongOwner.put("customer_id","foreign");
        ObjectNode badTime=event("BASIC_INFO_FAILED",102);badTime.put("created_at","invalid");
        ObjectNode wrongSource=event("BASIC_INFO_FAILED",103);wrongSource.put("source","python");
        ObjectNode falseSave=event("FULL_ANALYSIS_BUSINESS_SAVED",104);
        falseSave.withObject("payload").set("receipt",binding.deepCopy().put("persistence_status","saved"));
        ObjectNode falseSend=event("BUSINESS_REPLY_SYNCED",105);
        falseSend.withObject("payload").put("message_id","unverified").put("seq",2);
        List<ObjectNode> polluted=new ArrayList<>(events);
        polluted.addAll(List.of(wrongBinding,wrongAnalysis,wrongOwner,badTime,wrongSource,falseSave,falseSend));
        check(ordered.equals(WorkSummary.runtimeSteps(customer,task,binding,current,consumer -> polluted.forEach(consumer))),
                "stream preserves owner, source, timestamp, analysis identity, binding, save and delivery gates");

        ObjectNode snapshot=customer.deepCopy();snapshot.set("runtime_binding",binding);
        snapshot.set("runtime_task",task);snapshot.set("runtime_current",current);snapshot.set("working_summary",obj("summary","fixture"));
        AtomicInteger progressReads=new AtomicInteger();
        ObjectNode progress=RuntimeProgress.project(snapshot,consumer -> {
            check(progressReads.incrementAndGet()==1,"revision and runtime steps share a single pass");
            polluted.forEach(consumer);
        });
        check(progress.path("runtime_steps").equals(ordered)&&progress.path("revision").asInt()==105,"revision retains original max sequence semantics");
        check(progress.equals(RuntimeProgress.project(snapshot,polluted)),"RuntimeProgress List and stream overloads agree");
        check(RuntimeProgress.project(snapshot,List.of()).path("revision").asLong()==0,"empty source revision remains zero");

        String padding="x".repeat(4096);
        AtomicInteger generated=new AtomicInteger();
        ObjectNode large=RuntimeProgress.project(snapshot,consumer -> {
            for(int sequence=1;sequence<=30_000;sequence++) {
                ObjectNode row=event("BASIC_INFO_STARTED",sequence);
                row.withObject("payload").put("text",padding+sequence);
                consumer.accept(row);generated.incrementAndGet();
            }
        });
        check(generated.get()==30_000&&large.path("revision").asInt()==30_000,"large source consumes every event without retaining bodies");
        check(step((ArrayNode)large.path("runtime_steps"),"analysis").path("status").asText().equals("running"),"large stream retains latest branch signal");
        System.out.println("RuntimeProjectionStreamingContractCheck passed: one-pass runtime/revision, unordered List compatibility, identity/receipt gates, and 30,000 unique 4 KiB bodies.");
    }
}
