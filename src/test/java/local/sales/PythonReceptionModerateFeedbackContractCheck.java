package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import static local.sales.RoundScoreHarnessContractCheck.*;

/** Replays Python SOPEngine envelopes through the Java boundary; no model or business writes. */
public final class PythonReceptionModerateFeedbackContractCheck {
    private static final String MODERATE=PythonReception.MODERATE_SOP_ID;
    private static int checks;

    private static void accepts(ObjectNode command,ObjectNode result,String label) throws Exception {
        try {new PythonReception(ignored->result.deepCopy()).run(command.deepCopy());checks++;}
        catch(IOException failure) {throw new AssertionError("rejected valid moderate-feedback envelope: "+label,failure);}
    }

    private static void rejects(ObjectNode command,ObjectNode result,String label) throws Exception {
        try {new PythonReception(ignored->result.deepCopy()).run(command.deepCopy());}
        catch(IOException expected) {
            check(expected.getMessage().contains("mismatch"),"expected boundary rejection for "+label);
            checks++;return;
        }
        throw new AssertionError("accepted invalid moderate-feedback envelope: "+label);
    }

    private static ObjectNode previous(ObjectNode result) {return result.withObject("previous_sop_run");}
    private static ObjectNode facts(ObjectNode result) {return previous(result).withObject("projection").withObject("sales_facts");}

    private static void copyFacts(ObjectNode result) {
        JsonNode value=facts(result);
        result.withObject("projection").set("sales_facts",value.deepCopy());
        for(JsonNode envelope:new JsonNode[]{previous(result),result}) {
            JsonNode steps=envelope.path("run_state").path("steps");
            if(steps.isArray())for(JsonNode step:steps)if(step.isObject()&&step.has("sales_facts"))
                ((ObjectNode)step).set("sales_facts",value.deepCopy());
        }
    }

    private static void entryFences(ObjectNode command,ObjectNode valid) throws Exception {
        ObjectNode bad=valid.deepCopy();bad.withObject("transition").put("reason","negative_feedback_confirmed");
        rejects(command,bad,"dedicated moderate transition reason");
        for(String container:new String[]{"run_state","projection"}) {
            bad=valid.deepCopy();previous(bad).withObject(container).put("phase","awaiting");
            rejects(command,bad,"first consultation must finish: "+container);
        }
        bad=valid.deepCopy();previous(bad).withObject("projection").put("outcome","waiting");
        rejects(command,bad,"first consultation must have complete or incomplete outcome");
        bad=valid.deepCopy();previous(bad).withObject("projection").put("outcome","incomplete");
        accepts(command,bad,"completed incomplete intake may enter moderate feedback");
        for(String field:new String[]{"used_before","moderate_feedback"}) {
            bad=valid.deepCopy();facts(bad).remove(field);copyFacts(bad);
            rejects(command,bad,"required customer fact: "+field);
            bad=valid.deepCopy();facts(bad).withObject(field).put("status","unknown");copyFacts(bad);
            rejects(command,bad,"affirmative customer fact: "+field);
            bad=valid.deepCopy();facts(bad).withObject(field).put("evidence","fabricated customer statement");copyFacts(bad);
            rejects(command,bad,"original customer evidence: "+field);
        }
        for(String blocker:new String[]{"safety_issue","defer_purchase"}) {
            bad=valid.deepCopy();facts(bad).withObject(blocker).put("status","answered");copyFacts(bad);
            rejects(command,bad,"sales blocker: "+blocker);
        }
        for(String control:new String[]{"pause","stop","handoff"})for(String container:new String[]{"projection","analysis"}) {
            bad=valid.deepCopy();previous(bad).withObject(container).put("control",control);
            rejects(command,bad,"control blocks entry: "+container+" "+control);
        }
        for(String container:new String[]{"previous_sop_run","transition"}) {
            for(String field:new String[]{"scope","conversation_id","request_id","through_seq"}) {
                bad=valid.deepCopy();bad.withObject(container).withObject(container.equals("transition")?"source_binding":"binding").put(field,"other");
                rejects(command,bad,"original request binding: "+container+" "+field);
            }
        }
        bad=valid.deepCopy();bad.withObject("projection").withObject("slots").put("fabricated","slot");
        rejects(command,bad,"target preserves inherited slots");
        bad=valid.deepCopy();bad.put("sop_run_id",previous(bad).path("sop_run_id").asText());
        bad.withObject("run_state").set("id",bad.path("sop_run_id"));bad.withObject("transition").set("to_sop_run_id",bad.path("sop_run_id"));
        rejects(command,bad,"independent moderate run");
        ObjectNode wrongSource=command.deepCopy();wrongSource.put("sop_id","consultation_negative_feedback");
        bad=valid.deepCopy();previous(bad).put("sop_id","consultation_negative_feedback");
        bad.withObject("transition").put("from_sop_id","consultation_negative_feedback");
        rejects(wrongSource,bad,"moderate feedback rejects unregistered source transition");

        long sequence=Math.max(2,facts(valid).path("moderate_feedback").path("through_seq").asLong(4));
        for(long negativeSequence:new long[]{sequence,sequence+1}) {
            bad=valid.deepCopy();facts(bad).withObject("moderate_feedback").put("through_seq",sequence);
            ObjectNode negative=facts(bad).withObject("moderate_feedback").deepCopy();negative.put("field","negative_feedback").put("through_seq",negativeSequence);
            facts(bad).set("negative_feedback",negative);copyFacts(bad);
            rejects(command,bad,"negative report takes priority at sequence "+negativeSequence);
        }
        for(String missing:new String[]{"moderate_feedback","negative_feedback"}) {
            bad=valid.deepCopy();facts(bad).withObject("moderate_feedback").put("through_seq",sequence);
            ObjectNode negative=facts(bad).withObject("moderate_feedback").deepCopy();negative.put("field","negative_feedback").put("through_seq",sequence-1);
            facts(bad).set("negative_feedback",negative);facts(bad).withObject(missing).remove("through_seq");copyFacts(bad);
            rejects(command,bad,"ambiguous feedback ordering blocks entry: "+missing);
        }
        bad=valid.deepCopy();facts(bad).withObject("moderate_feedback").put("through_seq",sequence);
        ObjectNode negative=facts(bad).withObject("moderate_feedback").deepCopy();negative.put("field","negative_feedback").put("through_seq",sequence-1);
        facts(bad).set("negative_feedback",negative);copyFacts(bad);
        accepts(command,bad,"newer moderate report preserves historical negative fact");
    }

    private static void continuationFences(ObjectNode command,ObjectNode valid) throws Exception {
        ObjectNode bad=valid.deepCopy();bad.put("sop_run_id","another-moderate-run");bad.withObject("run_state").put("id","another-moderate-run");
        rejects(command,bad,"continuation keeps original moderate run identity");
        bad=valid.deepCopy();bad.remove(java.util.List.of("transition","previous_sop_run"));
        rejects(command,bad,"continuation retains archived source");
        bad=valid.deepCopy();previous(bad).withObject("analysis").put("fabricated",true);
        rejects(command,bad,"continuation cannot rewrite archived source");
        ObjectNode wrong=command.deepCopy();wrong.withObject(command.path("action").asText().equals("reply_prepared")?"prepared":"saved").withObject("binding").put("conversation_id","another");
        rejects(wrong,valid,"continuation stays in original conversation");
        wrong=command.deepCopy();wrong.putNull("saved");wrong.remove("prepared");
        rejects(wrong,valid,"moderate flow cannot begin without a saved run");
        if(command.path("action").asText().equals("delivered")) {
            wrong=command.deepCopy();wrong.withObject("binding").put("request_id","another-request");
            bad=valid.deepCopy();bad.set("binding",wrong.path("binding").deepCopy());
            rejects(wrong,bad,"delivery cannot bind a different request");
        }
    }

    private static void openingFences(ObjectNode command,ObjectNode valid) throws Exception {
        for(String container:new String[]{"run_state","projection"}) {
            ObjectNode bad=valid.deepCopy();previous(bad).withObject(container).put("phase","awaiting");
            rejects(command,bad,"opening questions must finish before moderate entry: "+container);
        }
        for(String field:new String[]{"recovery_status","usage_feedback"}) {
            ObjectNode bad=valid.deepCopy();facts(bad).remove(field);copyFacts(bad);
            rejects(command,bad,"opening requires answered recovery and usage questions: "+field);
            bad=valid.deepCopy();facts(bad).withObject(field).put("evidence","fabricated opening answer");copyFacts(bad);
            rejects(command,bad,"opening question has original customer evidence: "+field);
        }
    }

    private static void negativeFences(ObjectNode command,ObjectNode valid) throws Exception {
        for(String control:new String[]{"pause","stop","handoff"})for(String container:new String[]{"projection","analysis"}) {
            ObjectNode controlled=valid.deepCopy();previous(controlled).withObject(container).put("control",control);
            rejects(command,controlled,"control blocks negative transition: "+container+" "+control);
        }
        ObjectNode bad=valid.deepCopy();previous(bad).withObject("projection").put("stage","offer_package");
        rejects(command,bad,"negative transition requires negative-feedback stage");
        bad=valid.deepCopy();facts(bad).withObject("safety_issue").put("status","answered");copyFacts(bad);
        rejects(command,bad,"safety issue blocks negative sales transition");
        bad=valid.deepCopy();facts(bad).remove("negative_feedback");copyFacts(bad);
        rejects(command,bad,"negative fact required for negative transition");
        long sequence=Math.max(2,facts(valid).path("negative_feedback").path("through_seq").asLong(4));
        bad=valid.deepCopy();facts(bad).withObject("negative_feedback").put("through_seq",sequence);
        facts(bad).withObject("moderate_feedback").put("status","answered").put("through_seq",sequence+1);copyFacts(bad);
        rejects(command,bad,"older negative report cannot override newer moderate report");
        for(String missing:new String[]{"moderate_feedback","negative_feedback"}) {
            bad=valid.deepCopy();facts(bad).withObject("negative_feedback").put("through_seq",sequence);
            facts(bad).withObject("moderate_feedback").put("status","answered").put("through_seq",sequence-1);
            facts(bad).withObject(missing).remove("through_seq");copyFacts(bad);
            rejects(command,bad,"ambiguous ordering blocks negative transition: "+missing);
        }
        bad=valid.deepCopy();facts(bad).withObject("negative_feedback").put("through_seq",sequence);
        facts(bad).withObject("moderate_feedback").put("status","answered").put("through_seq",sequence);copyFacts(bad);
        accepts(command,bad,"same-turn explicit negative report takes priority");
        bad=valid.deepCopy();facts(bad).remove("moderate_feedback");copyFacts(bad);
        accepts(command,bad,"negative report without an answered moderate fact may continue");
    }

    public static void main(String[] args) throws Exception {
        if(args.length==0)throw new IllegalArgumentException("Pass the native moderate-feedback fixture JSON path");
        JsonNode recorded=ConcernAnalysisContext.JSON.readTree(Files.readString(Path.of(args[0])));
        JsonNode rows=recorded.path("rows");
        check(recorded.isObject()&&rows.isArray()&&!rows.isEmpty(),"native fixture root object with rows required");
        ObjectNode firstCommand=null,firstResult=null,continuationCommand=null,continuationResult=null;
        ObjectNode negativeCommand=null,negativeResult=null;
        ObjectNode openingCommand=null,openingResult=null;
        int recordedCount=0;
        for(JsonNode row:rows) {
            check(row.path("command").isObject()&&row.path("result").isObject(),"native fixture command/result objects");
            ObjectNode command=(ObjectNode)row.path("command"),result=(ObjectNode)row.path("result");
            accepts(command,result,"recorded "+recordedCount+" "+row.path("scenario").asText()+" "+command.path("action").asText());
            recordedCount++;
            String source=command.path("sop_id").asText(),target=result.path("sop_id").asText();
            if(source.equals(PythonReception.SOP_ID)&&target.equals(MODERATE)&&firstCommand==null) {
                firstCommand=command.deepCopy();firstResult=result.deepCopy();
            }
            if(source.equals(MODERATE)&&target.equals(MODERATE)
                    &&(continuationCommand==null||command.path("action").asText().equals("delivered"))) {
                continuationCommand=command.deepCopy();continuationResult=result.deepCopy();
            }
            if(source.equals(MODERATE)&&target.equals("consultation_negative_feedback")&&negativeCommand==null) {
                negativeCommand=command.deepCopy();negativeResult=result.deepCopy();
            }
            if(source.equals(PythonReception.OPENING_SOP_ID)&&target.equals(MODERATE)&&openingCommand==null) {
                openingCommand=command.deepCopy();openingResult=result.deepCopy();
            }
        }
        check(firstCommand!=null,"first-consultation moderate transition fixture required");
        check(continuationCommand!=null,"moderate same-run continuation fixture required");
        entryFences(firstCommand,firstResult);
        continuationFences(continuationCommand,continuationResult);
        if(negativeCommand!=null)negativeFences(negativeCommand,negativeResult);
        if(openingCommand!=null)openingFences(openingCommand,openingResult);
        System.out.println("PythonReceptionModerateFeedbackContractCheck passed: "+recordedCount+" native envelopes, "+checks
                +" checks; customer evidence, completed intake, independent run/archive, feedback ordering, request binding and continuation fences; no model/business writes.");
    }
}
