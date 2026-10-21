package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.nio.file.attribute.PosixFilePermissions;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.time.Instant;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;
import java.io.RandomAccessFile;

/** One internal JSON boundary. Java retains exclusive ownership of business sending. */
final class PythonReception {
    static final String VERSION = "reception-v1";
    static final String PREPARATION_VERSION = "reception-prepare-v1";
    static final String REPLY_RESULT_VERSION = "plaintext-v1";
    static final String SOP_ID = "first_consultation";
    static final String OPENING_SOP_ID = "repurchase_opening";
    static final String SOP_VERSION = "1";
    static final String REFUND_SOP_ID = "refund_after_sales";
    static final String MODERATE_SOP_ID = "repurchase_moderate_feedback";
    @FunctionalInterface interface Runner { ObjectNode run(ObjectNode command) throws Exception; }
    private final Runner runner;
    private boolean observedRuntime;
    private record RunKey(String scope,String conversation,String request) {}
    private final java.util.concurrent.ConcurrentHashMap<RunKey,ActiveRun> activeRuns=new java.util.concurrent.ConcurrentHashMap<>();
    private final java.util.Set<RunKey> interruptedRequests=java.util.concurrent.ConcurrentHashMap.newKeySet();
    private static final class ActiveRun {
        final Thread thread=Thread.currentThread();
        final boolean nativeRuntime;
        boolean interrupted;
        boolean finished;
        Process process;
        long interruptAt;
        ActiveRun(boolean nativeRuntime){this.nativeRuntime=nativeRuntime;}
        synchronized void attach(Process value) throws IOException {process=value;if(interrupted)signal();}
        private void signal() throws IOException {
            var stdin=process.getOutputStream();
            stdin.write("{\"action\":\"interrupt\"}\n".getBytes(StandardCharsets.UTF_8));stdin.flush();
        }
        synchronized void interrupt(){
            if(interrupted || finished)return;
            interrupted=true;interruptAt=System.nanoTime();
            if(nativeRuntime){if(process!=null)try{signal();}catch(IOException ignored){process.destroy();}}
            else thread.interrupt();
        }
        synchronized void finish(){finished=true;if(!nativeRuntime && interrupted)Thread.interrupted();}
        synchronized boolean interrupted(){return interrupted;}
        synchronized boolean cancellationExpired(){return interrupted && System.nanoTime()-interruptAt>TimeUnit.SECONDS.toNanos(5);}
    }
    boolean interrupt(String owner,String conversation,String request) {
        RunKey key=new RunKey(owner,conversation,request);
        interruptedRequests.add(key);
        ActiveRun run=activeRuns.get(key);
        if(run==null)return false;
        run.interrupt();return true;
    }
    private static RunKey runKey(ObjectNode command){JsonNode b=command.path("binding");
        return new RunKey(b.path("scope").asText(),b.path("conversation_id").asText(),b.path("request_id").asText());}
    PythonReception(Runner runner) { this.runner = runner; }
    static PythonReception nativeRuntime() { PythonReception runtime=new PythonReception(command -> {throw new IllegalStateException("native runtime");}); runtime.observedRuntime=true; return runtime; }

    /** Match the tree read from the JSON transport, including small integer widths. */
    static ObjectNode transportObject(ObjectNode value) throws IOException {
        return (ObjectNode)ConcernAnalysisContext.JSON.readTree(value.toString());
    }

    ObjectNode run(ObjectNode command) throws IOException { return run(command,row -> {}); }

    ObjectNode run(ObjectNode command,Consumer<ObjectNode> observer) throws IOException {
        command=transportObject(command);
        ActiveRun active=new ActiveRun(observedRuntime);
        RunKey key=runKey(command);
        if(activeRuns.putIfAbsent(key,active)!=null)throw new IOException("python_reception_duplicate_run");
        try {
            if(interruptedRequests.contains(key))throw new IOException("python_reception_interrupted");
            String action=command.path("action").asText();
            if(action.equals("reply_prepared") && (!command.path("prepared").path("prepared_version").asText().equals(PREPARATION_VERSION)
                    || !command.path("prepared").path("binding").equals(command.path("binding"))
                    || !command.path("prepared").path("prepared_binding").equals(command.path("binding"))))
                throw new IOException("python_reception_preparation_mismatch");
            ObjectNode result=observedRuntime?invoke(command.deepCopy(),observer,active):runner.run(command.deepCopy());
            if(active.interrupted())throw new IOException("python_reception_interrupted");
            if(command.path("action").asText().equals("inspect"))return result;
            if(result==null || !result.path("engine").asText().equals("agentscope.sop.SOPEngine")
                    || !result.path("sdk_version").asText().equals("2.0.9") || !result.path("version").asText().equals(VERSION)
                    || !result.path("binding").equals(command.path("binding")))
                throw new IOException("python_reception_binding_or_version_mismatch");
            // Model memory, SOP projection and persistence are auxiliary to
            // an already generated public answer. Host request ownership is
            // still mandatory; unusable SOP state is never silently adopted.
            boolean sopStateUsable;
            try {
                sopStateUsable=validSopIdentity(command,result)
                        &&result.path("run_state").isObject()&&result.path("projection").isObject()
                        &&!result.path("sop_run_id").asText().isBlank()
                        &&result.path("run_state").path("id").equals(result.path("sop_run_id"));
                for(JsonNode error:result.path("metadata").path("errors"))
                    if(error.path("stage").asText().equals("sop_projection"))sopStateUsable=false;
            } catch(RuntimeException metadataFailure) { sopStateUsable=false; }
            result.put("sop_state_usable",sopStateUsable);
            if(!sopStateUsable) {
                if(!java.util.Set.of("prepare","reply","reply_prepared").contains(action))
                    throw new IOException("python_reception_sop_state_invalid");
                ObjectNode metadata=result.path("metadata") instanceof ObjectNode object?object:result.putObject("metadata");
                var errors=metadata.path("errors") instanceof com.fasterxml.jackson.databind.node.ArrayNode array?array:metadata.putArray("errors");
                errors.addObject().put("stage","sop_projection").put("code","invalid_sop_metadata")
                        .put("message","SOP metadata was not adopted");
            }
            if(action.equals("prepare") && (!result.path("prepared_version").asText().equals(PREPARATION_VERSION)
                    || !result.path("prepared_binding").equals(command.path("binding")) || !result.path("reply_text").isNull()))
                throw new IOException("python_reception_preparation_mismatch");
            if(action.equals("reply")||action.equals("reply_prepared")) {
                if(!result.path("reply_result_version").asText().equals(REPLY_RESULT_VERSION))
                    throw new IOException("python_reception_reply_protocol_mismatch");
                // Empty public output is a real generation outcome. The host
                // records failure and creates no customer message; no fallback.
                if(!result.path("reply_text").isTextual()&&!result.path("reply_text").isNull())
                    result.putNull("reply_text");
            }
            return result;
        } catch(IOException failure) { throw failure; }
        catch(Exception failure) { throw new IOException(active.interrupted()?"python_reception_interrupted":"python_reception_failed",failure); }
        finally {active.finish();activeRuns.remove(key,active);}
    }

    /** Validate evidence-backed SOP transitions while preserving the source run. */
    private static boolean validSopIdentity(ObjectNode command,ObjectNode result) {
        if(result.path("sop_id").asText().equals(REFUND_SOP_ID))
            return command.path("sop_id").asText().equals(REFUND_SOP_ID)
                    ?validRefundContinuation(command,result):validRefundTransition(command,result);
        if(!result.path("sop_id").equals(command.path("sop_id"))
                &&result.path("transition").path("reason").asText().equals("model_selected_next_sop"))
            return validModelRoutingTransition(command,result);
        if(result.path("sop_id").asText().equals(command.path("sop_id").asText())
                && result.path("sop_version").asText().equals(command.path("sop_version").asText())) {
            JsonNode source=command.path("action").asText().equals("reply_prepared")?command.path("prepared"):command.path("saved");
            if((result.path("transition").path("reason").asText().equals("model_selected_next_sop")
                    ||source.path("transition").path("reason").asText().equals("model_selected_next_sop"))
                    &&!validModelRoutingContinuation(command,result,source))return false;
            if(result.path("sop_id").asText().equals(MODERATE_SOP_ID)
                    &&(!java.util.Set.of("prepare","reply","reply_prepared","delivered").contains(command.path("action").asText())
                        ||!source.isObject()||!source.path("sop_id").asText().equals(MODERATE_SOP_ID)
                        ||!source.path("sop_version").asText().equals(SOP_VERSION)
                        ||!result.path("sop_version").asText().equals(SOP_VERSION)
                        ||result.path("sop_run_id").asText().isBlank()
                        ||!source.path("sop_run_id").equals(result.path("sop_run_id"))
                        ||!source.path("run_state").path("id").equals(result.path("sop_run_id"))
                        ||!result.path("run_state").path("id").equals(result.path("sop_run_id"))
                        ||!sameConversation(source.path("binding"),command.path("binding"))
                        ||command.path("action").asText().equals("delivered")&&!source.path("binding").equals(command.path("binding"))))return false;
            if(!result.has("transition")&&!result.has("previous_sop_run"))return !source.has("transition")&&!source.has("previous_sop_run");
            return java.util.Set.of("repurchase_positive_feedback",MODERATE_SOP_ID,"consultation_negative_feedback","first_use_recommendation","first_use_other_medication","internet_hospital_referral","consultation_unknown_diagnosis","first_consultation_purchase","preventive_care_consultation",OPENING_SOP_ID,SOP_ID).contains(result.path("sop_id").asText())
                    && result.path("transition").isObject()&&result.path("previous_sop_run").isObject()
                    &&result.path("transition").equals(source.path("transition"))
                    &&result.path("previous_sop_run").equals(source.path("previous_sop_run"))
                    &&(!java.util.Set.of("internet_hospital_referral","consultation_unknown_diagnosis","preventive_care_consultation",SOP_ID).contains(result.path("sop_id").asText())
                        ||(!result.path("sop_run_id").asText().isBlank()
                            &&result.path("sop_run_id").equals(source.path("sop_run_id"))
                            &&result.path("run_state").path("id").equals(result.path("sop_run_id"))));
        }
        String action=command.path("action").asText();
        String sourceId=command.path("sop_id").asText(),targetId=result.path("sop_id").asText();
        boolean moderate=targetId.equals(MODERATE_SOP_ID);
        boolean negative=targetId.equals("consultation_negative_feedback");
        boolean firstUse=targetId.equals("first_use_recommendation");
        boolean medication=targetId.equals("first_use_other_medication");
        boolean referral=targetId.equals("internet_hospital_referral");
        boolean unknownDiagnosis=targetId.equals("consultation_unknown_diagnosis");
        boolean preventiveCare=targetId.equals("preventive_care_consultation");
        boolean reassessment=sourceId.equals("preventive_care_consultation")&&targetId.equals(SOP_ID);
        boolean consultationPurchase=targetId.equals("first_consultation_purchase");
        boolean repurchaseNegative=negative&&java.util.Set.of("repurchase_positive_feedback",MODERATE_SOP_ID).contains(sourceId);
        boolean repurchaseModerate=moderate&&sourceId.equals("repurchase_positive_feedback");
        boolean negativeContinuation=sourceId.equals("consultation_negative_feedback")&&targetId.equals("repurchase_positive_feedback");
        boolean activePurchaseSource=consultationPurchase&&java.util.Set.of("first_use_recommendation","first_use_other_medication").contains(sourceId);
        boolean medicationPurchase=firstUse&&sourceId.equals("first_use_other_medication");
        boolean openingSource=sourceId.equals(OPENING_SOP_ID);
        boolean allowedSource=moderate?java.util.Set.of(SOP_ID,OPENING_SOP_ID,"repurchase_positive_feedback").contains(sourceId):reassessment|| (consultationPurchase?java.util.Set.of(SOP_ID,"first_use_recommendation","first_use_other_medication").contains(sourceId)
                :medication?java.util.Set.of(SOP_ID,"first_use_recommendation","first_consultation_purchase").contains(sourceId):medicationPurchase||repurchaseNegative||negativeContinuation||sourceId.equals(SOP_ID)
                    ||(openingSource&&(moderate||negative||targetId.equals("repurchase_positive_feedback"))));
        if(!java.util.Set.of("prepare","reply","reply_prepared").contains(action)
                || !allowedSource
                || !command.path("sop_version").asText().equals(SOP_VERSION)
                || !(moderate||negative||firstUse||medication||referral||unknownDiagnosis||preventiveCare||reassessment||consultationPurchase||targetId.equals("repurchase_positive_feedback"))
                || !result.path("sop_version").asText().equals("1"))return false;
        JsonNode transition=result.path("transition"),previous=result.path("previous_sop_run"),saved=command.path("saved");
        String oldRun=previous.path("sop_run_id").asText(),newRun=result.path("sop_run_id").asText();
        if(oldRun.isBlank()||newRun.isBlank()||oldRun.equals(newRun)
                ||!previous.path("version").asText().equals(VERSION)
                ||!previous.path("engine").asText().equals("agentscope.sop.SOPEngine")
                ||!previous.path("sdk_version").asText().equals("2.0.9")
                ||!previous.path("sop_id").asText().equals(sourceId)
                ||!previous.path("sop_version").asText().equals(SOP_VERSION)
                ||!previous.path("binding").equals(command.path("binding"))
                ||!previous.path("run_state").path("id").asText().equals(oldRun)
                ||!result.path("run_state").path("id").asText().equals(newRun)
                ||(!reassessment&&!medication&&!medicationPurchase&&!activePurchaseSource&&!repurchaseNegative&&!repurchaseModerate&&!negativeContinuation&&(!previous.path("run_state").path("phase").asText().equals("completed")
                    ||!(referral?previous.path("projection").path("outcome").asText().equals("referral")
                        :unknownDiagnosis?previous.path("projection").path("outcome").asText().equals("unknown_diagnosis")
                        :preventiveCare?previous.path("projection").path("outcome").asText().equals("preventive_care")
                        :java.util.Set.of("complete","incomplete").contains(previous.path("projection").path("outcome").asText()))))
                ||(negative&&!repurchaseNegative&&!previous.path("projection").path("phase").asText().equals("completed"))
                ||(repurchaseNegative&&(!previous.path("projection").path("stage").asText().equals("negative_feedback")
                    ||previous.path("projection").path("sales_facts").path("safety_issue").path("status").asText().equals("answered")))
                ||(negative&&!transition.path("reason").asText().equals("negative_feedback_confirmed"))
                ||!java.util.Set.of("continue","purchase","resume").contains(previous.path("projection").path("control").asText())
                ||(medication&&!transition.path("reason").asText().equals("other_medication_confirmed"))
                ||(referral&&(!transition.path("reason").asText().equals("disease_referral_confirmed")
                    ||!previous.path("projection").path("phase").asText().equals("completed")))
                ||!transition.path("source_binding").equals(command.path("binding"))
                ||!transition.path("from_sop_id").equals(previous.path("sop_id"))
                ||!transition.path("from_sop_version").equals(previous.path("sop_version"))
                ||!transition.path("from_sop_run_id").asText().equals(oldRun)
                ||!transition.path("to_sop_id").equals(result.path("sop_id"))
                ||!transition.path("to_sop_version").equals(result.path("sop_version"))
                ||!transition.path("to_sop_run_id").asText().equals(newRun))return false;
        if(saved.isObject()&&(!saved.path("sop_id").asText().equals(sourceId)
                ||!saved.path("sop_version").asText().equals(SOP_VERSION)
                ||!saved.path("sop_run_id").asText().equals(oldRun)
                ||!saved.path("binding").path("scope").equals(command.path("binding").path("scope"))
                ||!saved.path("binding").path("conversation_id").equals(command.path("binding").path("conversation_id"))))return false;
        JsonNode facts=previous.path("projection").path("sales_facts");
        if(!facts.isObject()||!facts.equals(result.path("projection").path("sales_facts")))return false;
        if(moderate&&!validModerateTransition(result,previous,facts,sourceId))return false;
        if(negative&&sourceId.equals(MODERATE_SOP_ID)
                &&(!latestNegativeFeedback(facts)
                    ||!java.util.Set.of("continue","purchase","resume").contains(previous.path("analysis").path("control").asText())
                    ||!previous.path("projection").path("slots").equals(result.path("projection").path("slots"))))return false;
        if(openingSource&&(!validOpeningCompletion(command,previous)
                ||!previous.path("projection").path("slots").isObject()
                ||!previous.path("projection").path("slots").equals(result.path("projection").path("slots"))))return false;
        if(preventiveCare) {
            if(!transition.path("reason").asText().equals("preventive_care_confirmed")
                    ||!previous.path("projection").path("phase").asText().equals("completed")
                    ||!validPreventiveCareFacts(command,previous)
                    ||!previous.path("projection").path("slots").equals(result.path("projection").path("slots")))return false;
        } else if(sourceId.equals(SOP_ID)&&validPreventiveCareFacts(command,previous))return false;
        if(reassessment&&!validPreventiveCareReassessment(command,result,previous))return false;
        if(negativeContinuation&&!validNegativeContinuation(command,result,previous,facts))return false;
        if(targetId.equals("repurchase_positive_feedback")) {
            for(String blocker:negativeContinuation?java.util.List.of("safety_issue","defer_purchase"):java.util.List.of("negative_feedback","safety_issue","defer_purchase"))
                if(facts.path(blocker).path("status").asText().equals("answered"))return false;
            if(!negativeContinuation&&facts.path("positive_feedback").path("status").asText().equals("declined")
                    &&!java.util.List.of("不想说","不方便说","不愿说","不愿回答","不想回答","不说").stream()
                    .anyMatch(facts.path("positive_feedback").path("value").asText()::contains))return false;
        }
        if(referral) {
            JsonNode diagnosis=previous.path("projection").path("slots").path("diagnosis");
            String evidence=diagnosis.path("evidence").asText(),value=diagnosis.path("value").asText();
            if(!diagnosis.path("status").asText().equals("answered")||evidence.isBlank()||value.isBlank()
                    ||!evidence.contains(value)||!hasCustomerQuote(command.path("context"),evidence))return false;
        }
        if(unknownDiagnosis) {
            JsonNode diagnosis=previous.path("projection").path("slots").path("diagnosis");
            JsonNode signal=facts.path("diagnosis_unknown");
            String evidence=diagnosis.path("evidence").asText(),value=diagnosis.path("value").asText();
            String signalValue=signal.path("value").asText();
            boolean shortUnknown=java.util.Set.of("不知道","不清楚","记不清","记不得","不记得","忘了","没印象","不了解")
                    .contains(value.strip().replaceAll("^[，,。.!！?？]+|[，,。.!！?？]+$",""));
            JsonNode asked=previous.path("projection").path("asked");
            boolean diagnosisAsked=asked.isArray()&&!asked.isEmpty()&&asked.get(asked.size()-1).asText().equals("diagnosis");
            if(!transition.path("reason").asText().equals("diagnosis_unknown_confirmed")
                    ||!previous.path("projection").path("phase").asText().equals("completed")
                    ||!diagnosis.path("status").asText().equals("unknown")
                    ||(shortUnknown&&!diagnosisAsked)
                    ||!(signal.path("status").asText().equals("answered")||(shortUnknown&&signal.path("status").asText().equals("unknown")))
                    ||evidence.isBlank()||value.isBlank()||!evidence.contains(value)
                    ||!signal.path("evidence").asText().equals(evidence)||signalValue.isBlank()||!evidence.contains(signalValue)
                    ||!hasCustomerQuote(command.path("context"),evidence)
                    ||!previous.path("projection").path("slots").equals(result.path("projection").path("slots")))return false;
        }
        if(medicationPurchase&&!validMedicationPurchase(command,result,previous,facts))return false;
        if(consultationPurchase&&!validConsultationPurchase(command,result,previous,facts))return false;
        for(String field:consultationPurchase||unknownDiagnosis||preventiveCare||reassessment||negativeContinuation?java.util.List.<String>of():referral?java.util.List.of("disease_referral")
                :moderate?java.util.List.of("used_before","moderate_feedback")
                :negative?java.util.List.of("used_before","negative_feedback")
                :medication||medicationPurchase?java.util.List.of("used_before","other_medication")
                :firstUse?java.util.List.of("used_before","recommendation_intent")
                :java.util.List.of("used_before")) {
            JsonNode fact=facts.path(field);
            String evidence=fact.path("evidence").asText(),value=fact.path("value").asText();
            String expectedStatus=(firstUse||medication)&&field.equals("used_before")?"declined":"answered";
            if(!fact.path("status").asText().equals(expectedStatus)||evidence.isBlank()||value.isBlank()
                    ||!evidence.contains(value)||!hasCustomerQuote(command.path("context"),evidence))return false;
        }
        if(action.equals("reply_prepared")&&(!result.path("transition").equals(command.path("prepared").path("transition"))
                ||!previous.equals(command.path("prepared").path("previous_sop_run"))
                ||!result.path("sop_id").equals(command.path("prepared").path("sop_id"))
                ||!result.path("sop_version").equals(command.path("prepared").path("sop_version"))
                ||!result.path("sop_run_id").equals(command.path("prepared").path("sop_run_id"))))return false;
        return previous.path("analysis").isObject();
    }

    /** The analysis Agent chooses the business route; Java checks provenance and protocol only. */
    private static boolean validModelRoutingTransition(ObjectNode command,ObjectNode result) {
        String action=command.path("action").asText(),sourceId=command.path("sop_id").asText();
        String targetId=result.path("sop_id").asText();
        boolean collectionSource=java.util.Set.of(SOP_ID,OPENING_SOP_ID).contains(sourceId);
        boolean activeDoctorSource=java.util.Set.of("first_use_other_medication","first_use_recommendation",
                "first_consultation_purchase","repurchase_positive_feedback",MODERATE_SOP_ID,
                "consultation_negative_feedback","preventive_care_consultation").contains(sourceId);
        if(!java.util.Set.of("prepare","reply","reply_prepared").contains(action)
                ||!(collectionSource||activeDoctorSource)
                ||activeDoctorSource&&!java.util.Set.of("internet_hospital_referral","consultation_unknown_diagnosis").contains(targetId)
                ||!java.util.Set.of("first_consultation_purchase","repurchase_positive_feedback",MODERATE_SOP_ID,
                    "consultation_negative_feedback","first_use_other_medication","internet_hospital_referral",
                    "consultation_unknown_diagnosis","preventive_care_consultation").contains(targetId)
                ||!command.path("sop_version").asText().equals(SOP_VERSION)
                ||!result.path("sop_version").asText().equals(SOP_VERSION))return false;
        JsonNode previous=result.path("previous_sop_run"),transition=result.path("transition");
        JsonNode projection=previous.path("projection"),analysis=previous.path("analysis"),saved=command.path("saved");
        JsonNode decision=analysis.path("routing_decision"),binding=command.path("binding");
        String oldRun=previous.path("sop_run_id").asText(),newRun=result.path("sop_run_id").asText();
        if(!previous.isObject()||!transition.isObject()||!analysis.isObject()||!binding.isObject()
                ||oldRun.isBlank()||newRun.isBlank()||oldRun.equals(newRun)
                ||!previous.path("version").asText().equals(VERSION)
                ||!previous.path("engine").asText().equals("agentscope.sop.SOPEngine")
                ||!previous.path("sdk_version").asText().equals("2.0.9")
                ||!previous.path("sop_id").asText().equals(sourceId)
                ||!previous.path("sop_version").asText().equals(SOP_VERSION)
                ||!previous.path("binding").equals(binding)
                ||!previous.path("run_state").path("id").asText().equals(oldRun)
                ||!result.path("run_state").path("id").asText().equals(newRun)
                ||collectionSource&&(!previous.path("run_state").path("phase").asText().equals("completed")
                    ||!projection.path("phase").asText().equals("completed")
                    ||!java.util.Set.of("complete","incomplete","referral","unknown_diagnosis","preventive_care")
                        .contains(projection.path("outcome").asText()))
                ||activeDoctorSource&&(!java.util.Set.of("awaiting","completed").contains(previous.path("run_state").path("phase").asText())
                    ||!java.util.Set.of("awaiting","completed").contains(projection.path("phase").asText()))
                ||!java.util.Set.of("continue","purchase","resume").contains(projection.path("control").asText())
                ||!java.util.Set.of("continue","purchase","resume").contains(analysis.path("control").asText())
                ||!java.util.Set.of("continue","purchase","resume").contains(result.path("projection").path("control").asText())
                ||!projection.path("slots").isObject()||!projection.path("sales_facts").isObject()
                ||!projection.path("slots").equals(result.path("projection").path("slots"))
                ||!projection.path("sales_facts").equals(result.path("projection").path("sales_facts"))
                ||!transition.path("source_binding").equals(binding)
                ||!transition.path("from_sop_id").equals(previous.path("sop_id"))
                ||!transition.path("from_sop_version").equals(previous.path("sop_version"))
                ||!transition.path("from_sop_run_id").asText().equals(oldRun)
                ||!transition.path("to_sop_id").equals(result.path("sop_id"))
                ||!transition.path("to_sop_version").equals(result.path("sop_version"))
                ||!transition.path("to_sop_run_id").asText().equals(newRun)
                ||!decision.isObject()||decision.size()!=4
                ||!decision.path("target_sop_id").isTextual()||!decision.path("target_sop_id").asText().equals(targetId)
                ||!decision.path("rationale").isTextual()||decision.path("rationale").asText().isBlank()
                ||!decision.equals(transition.path("routing_decision"))
                ||!validRoutingEvidence(command.path("context"),decision))return false;
        if(saved.isObject()&&(!saved.path("sop_id").asText().equals(sourceId)
                ||!saved.path("sop_version").asText().equals(SOP_VERSION)
                ||!saved.path("sop_run_id").asText().equals(oldRun)
                ||!saved.path("run_state").path("id").asText().equals(oldRun)
                ||!sameConversation(saved.path("binding"),binding)))return false;
        // Safety and an explicit current refund retain precedence over ordinary selling.
        if(projection.path("sales_facts").path("safety_issue").path("status").asText().equals("answered")
                &&java.util.Set.of("first_consultation_purchase","repurchase_positive_feedback",MODERATE_SOP_ID,
                    "first_use_other_medication").contains(targetId))return false;
        for(JsonNode update:analysis.path("updates"))
            if(update.path("field").asText().equals("refund_request")
                    &&update.path("status").asText().equals("answered")
                    &&update.path("source").asText().equals("current"))return false;
        return !action.equals("reply_prepared")
                ||(transition.equals(command.path("prepared").path("transition"))
                    &&previous.equals(command.path("prepared").path("previous_sop_run"))
                    &&result.path("sop_id").equals(command.path("prepared").path("sop_id"))
                    &&result.path("sop_version").equals(command.path("prepared").path("sop_version"))
                    &&result.path("sop_run_id").equals(command.path("prepared").path("sop_run_id")));
    }

    private static boolean validRoutingEvidence(JsonNode context,JsonNode decision) {
        if(!decision.path("source").isTextual()||!decision.path("evidence").isTextual())return false;
        String source=decision.path("source").asText(),evidence=decision.path("evidence").asText();
        if(evidence.isBlank())return false;
        if(source.equals("current"))return context.path("new_customer_message").isTextual()
                &&context.path("new_customer_message").asText().contains(evidence);
        if(!source.matches("prior:[0-9]+"))return false;
        try {
            JsonNode row=context.path("prior_messages").path(Integer.parseInt(source.substring(6)));
            return row.path("role").asText().equals("user")&&row.path("content").isTextual()
                    &&row.path("content").asText().contains(evidence);
        } catch(NumberFormatException invalid){return false;}
    }

    private static boolean validModelRoutingContinuation(ObjectNode command,ObjectNode result,JsonNode source) {
        String action=command.path("action").asText();
        return java.util.Set.of("prepare","reply","reply_prepared","delivered").contains(action)
                &&source.isObject()&&!result.path("sop_run_id").asText().isBlank()
                &&source.path("sop_id").equals(result.path("sop_id"))
                &&source.path("sop_version").equals(result.path("sop_version"))
                &&result.path("sop_run_id").equals(source.path("sop_run_id"))
                &&source.path("run_state").path("id").equals(result.path("sop_run_id"))
                &&result.path("run_state").path("id").equals(result.path("sop_run_id"))
                &&sameConversation(source.path("binding"),command.path("binding"))
                &&(!java.util.Set.of("delivered","reply_prepared").contains(action)
                    ||source.path("binding").equals(command.path("binding")));
    }

    /** A neutral effect report has its own continuation and cannot override a newer negative report. */
    private static boolean validModerateTransition(JsonNode result,JsonNode previous,JsonNode facts,String sourceId) {
        JsonNode projection=previous.path("projection"),negative=facts.path("negative_feedback"),moderate=facts.path("moderate_feedback");
        if(!result.path("transition").path("reason").asText().equals("moderate_feedback_confirmed")
                ||!java.util.Set.of("continue","purchase","resume").contains(previous.path("analysis").path("control").asText())
                ||!projection.path("slots").isObject()||!projection.path("slots").equals(result.path("projection").path("slots"))
                ||sourceId.equals(SOP_ID)&&!projection.path("phase").asText().equals("completed"))return false;
        for(String blocker:java.util.List.of("safety_issue","defer_purchase"))
            if(facts.path(blocker).path("status").asText().equals("answered"))return false;
        return !negative.path("status").asText().equals("answered")
                ||(negative.path("through_seq").isIntegralNumber()&&moderate.path("through_seq").isIntegralNumber()
                    &&negative.path("through_seq").asLong()<moderate.path("through_seq").asLong());
    }

    private static boolean latestNegativeFeedback(JsonNode facts) {
        JsonNode negative=facts.path("negative_feedback"),moderate=facts.path("moderate_feedback");
        return negative.path("status").asText().equals("answered")
                &&(!moderate.path("status").asText().equals("answered")
                    ||(negative.path("through_seq").isIntegralNumber()&&moderate.path("through_seq").isIntegralNumber()
                        &&negative.path("through_seq").asLong()>=moderate.path("through_seq").asLong()));
    }

    private static boolean validOpeningCompletion(ObjectNode command,JsonNode previous) {
        JsonNode projection=previous.path("projection");
        if(!previous.path("run_state").path("phase").asText().equals("completed")
                ||!projection.path("phase").asText().equals("completed")
                ||!java.util.Set.of("complete","incomplete").contains(projection.path("outcome").asText()))return false;
        for(String field:java.util.List.of("recovery_status","usage_feedback")) {
            JsonNode fact=projection.path("sales_facts").path(field);
            String evidence=fact.path("evidence").asText(),value=fact.path("value").asText();
            if(!java.util.Set.of("answered","unknown","declined","refused").contains(fact.path("status").asText())
                    ||value.isBlank()||evidence.isBlank()||!evidence.contains(value)
                    ||!hasCustomerQuote(command.path("context"),evidence))return false;
        }
        return true;
    }

    /** Refund demonstrations use customer facts and may interrupt an unfinished sales run. */
    private static boolean validRefundTransition(ObjectNode command,ObjectNode result) {
        String action=command.path("action").asText(),sourceId=command.path("sop_id").asText();
        if(!java.util.Set.of("prepare","reply","reply_prepared").contains(action)
                ||!java.util.Set.of(SOP_ID,OPENING_SOP_ID,"repurchase_positive_feedback",MODERATE_SOP_ID,"consultation_negative_feedback",
                    "first_use_recommendation","first_use_other_medication","internet_hospital_referral",
                    "consultation_unknown_diagnosis","first_consultation_purchase","preventive_care_consultation").contains(sourceId)
                ||!command.path("sop_version").asText().equals(SOP_VERSION)||!validRefundProjection(result))return false;
        JsonNode previous=result.path("previous_sop_run"),transition=result.path("transition"),saved=command.path("saved");
        String oldRun=previous.path("sop_run_id").asText(),newRun=result.path("sop_run_id").asText();
        if(!previous.isObject()||!transition.isObject()||oldRun.isBlank()||oldRun.equals(newRun)
                ||!previous.path("version").asText().equals(VERSION)
                ||!previous.path("engine").asText().equals("agentscope.sop.SOPEngine")
                ||!previous.path("sdk_version").asText().equals("2.0.9")
                ||!previous.path("sop_id").asText().equals(sourceId)
                ||!previous.path("sop_version").asText().equals(SOP_VERSION)
                ||!previous.path("binding").equals(command.path("binding"))
                ||!previous.path("run_state").isObject()||!previous.path("projection").isObject()
                ||!previous.path("run_state").path("id").asText().equals(oldRun)
                ||!previous.path("analysis").isObject()
                ||!java.util.Set.of("continue","purchase","resume").contains(previous.path("analysis").path("control").asText())
                ||!java.util.Set.of("continue","purchase","resume").contains(previous.path("projection").path("control").asText())
                ||!transition.path("reason").asText().equals("customer_refund_requested")
                ||!transition.path("source_binding").equals(command.path("binding"))
                ||!transition.path("from_sop_id").equals(previous.path("sop_id"))
                ||!transition.path("from_sop_version").equals(previous.path("sop_version"))
                ||!transition.path("from_sop_run_id").asText().equals(oldRun)
                ||!transition.path("to_sop_id").equals(result.path("sop_id"))
                ||!transition.path("to_sop_version").equals(result.path("sop_version"))
                ||!transition.path("to_sop_run_id").asText().equals(newRun))return false;
        if(saved.isObject()&&(!saved.path("sop_id").asText().equals(sourceId)
                ||!saved.path("sop_version").asText().equals(SOP_VERSION)
                ||!saved.path("sop_run_id").asText().equals(oldRun)
                ||!saved.path("run_state").path("id").asText().equals(oldRun)
                ||!sameConversation(saved.path("binding"),command.path("binding"))))return false;
        JsonNode facts=previous.path("projection").path("sales_facts"),request=facts.path("refund_request");
        if(!facts.isObject()||!facts.equals(result.path("projection").path("sales_facts"))
                ||!previous.path("projection").path("slots").isObject()
                ||!previous.path("projection").path("slots").equals(result.path("projection").path("slots"))
                ||!request.path("status").asText().equals("answered")
                ||!request.path("source").asText().equals("current")||!validCurrentQuote(command,request)
                ||!request.path("request_id").equals(command.path("binding").path("request_id"))
                ||!request.path("through_seq").equals(command.path("binding").path("through_seq")))return false;
        return !action.equals("reply_prepared")||(transition.equals(command.path("prepared").path("transition"))
                &&previous.equals(command.path("prepared").path("previous_sop_run"))
                &&result.path("sop_id").equals(command.path("prepared").path("sop_id"))
                &&result.path("sop_version").equals(command.path("prepared").path("sop_version"))
                &&result.path("sop_run_id").equals(command.path("prepared").path("sop_run_id")));
    }

    private static boolean validRefundContinuation(ObjectNode command,ObjectNode result) {
        String action=command.path("action").asText();
        if(!java.util.Set.of("prepare","reply","reply_prepared","delivered").contains(action)
                ||!command.path("sop_version").asText().equals(SOP_VERSION)||!validRefundProjection(result))return false;
        JsonNode source=action.equals("reply_prepared")?command.path("prepared"):command.path("saved");
        if(!source.isObject())return false;
        if(!source.path("sop_id").asText().equals(REFUND_SOP_ID)
                ||!source.path("sop_version").asText().equals(SOP_VERSION)
                ||!source.path("sop_run_id").equals(result.path("sop_run_id"))
                ||!source.path("run_state").path("id").equals(result.path("sop_run_id"))
                ||!sameConversation(source.path("binding"),command.path("binding"))
                ||action.equals("delivered")&&!source.path("binding").equals(command.path("binding")))return false;
        if(!result.has("transition")&&!result.has("previous_sop_run"))
            return !source.has("transition")&&!source.has("previous_sop_run");
        return result.path("transition").isObject()&&result.path("previous_sop_run").isObject()
                &&result.path("transition").equals(source.path("transition"))
                &&result.path("previous_sop_run").equals(source.path("previous_sop_run"));
    }

    private static boolean validRefundProjection(JsonNode result) {
        return result.path("sop_version").asText().equals(SOP_VERSION)
                &&!result.path("sop_run_id").asText().isBlank()
                &&result.path("run_state").path("id").equals(result.path("sop_run_id"))
                &&result.path("projection").path("fact_basis").asText().equals("customer_messages")
                &&result.path("projection").path("completion_basis").asText().equals("conversation_only");
    }

    private static boolean sameConversation(JsonNode saved,JsonNode current) {
        return saved.path("scope").equals(current.path("scope"))
                &&saved.path("conversation_id").equals(current.path("conversation_id"));
    }

    /** A delivered course explanation can continue a negative-feedback run without inventing improvement. */
    private static boolean validNegativeContinuation(ObjectNode command,ObjectNode result,JsonNode previous,JsonNode facts) {
        JsonNode saved=command.path("saved"),source=previous.path("run_state").path("steps").path(0),
                savedState=saved.path("run_state").path("steps").path(0),target=result.path("run_state").path("steps").path(0),
                projection=previous.path("projection"),analysis=previous.path("analysis");
        if(!result.path("transition").path("reason").asText().equals("negative_feedback_no_discomfort_continuation")
                ||!saved.isObject()||!saved.path("version").asText().equals(VERSION)
                ||!saved.path("engine").asText().equals("agentscope.sop.SOPEngine")||!saved.path("sdk_version").asText().equals("2.0.9")
                ||!saved.path("run_state").path("id").equals(saved.path("sop_run_id"))
                ||saved.path("binding").path("request_id").asText().isBlank()
                ||!saved.path("binding").path("through_seq").isIntegralNumber()
                ||saved.path("binding").path("through_seq").asLong()>=command.path("binding").path("through_seq").asLong()
                ||!analysis.isObject()||!analysis.equals(result.path("analysis"))||!analysis.path("updates").isArray()
                ||!java.util.Set.of("continue","purchase","resume").contains(analysis.path("control").asText())
                ||!source.path("control").equals(projection.path("control"))
                ||!java.util.Set.of("continue","purchase","resume").contains(result.path("projection").path("control").asText())
                ||!target.path("control").equals(result.path("projection").path("control"))
                ||!facts.path("used_before").path("status").asText().equals("answered")
                ||!facts.path("negative_feedback").path("status").asText().equals("answered")
                ||!saved.path("projection").path("sales_facts").path("negative_feedback").path("status").asText().equals("answered")
                ||!source.path("sales_facts").equals(facts)||!target.path("sales_facts").equals(facts)
                ||!savedState.path("sales_facts").equals(saved.path("projection").path("sales_facts"))
                ||!source.path("inherited_slots").equals(projection.path("slots"))
                ||!target.path("inherited_slots").equals(result.path("projection").path("slots"))
                ||!projection.path("slots").equals(result.path("projection").path("slots"))
                ||!safeNegativeOffer(projection)||!safeNegativeOffer(saved.path("projection"))
                ||!source.path("course_offer_delivered").asBoolean()||!savedState.path("course_offer_delivered").asBoolean()
                ||!noPostUseDiscomfort(facts))return false;
        String offered=source.path("course_offer_request_id").asText();JsonNode receipt=source.path("deliveries").path(offered);
        if(offered.isBlank()||!source.path("course_offer_request_id").equals(savedState.path("course_offer_request_id"))
                ||!source.path("course_offer_request_id").equals(projection.path("course_offer_request_id"))
                ||!savedState.path("course_offer_request_id").equals(saved.path("projection").path("course_offer_request_id"))
                ||!receipt.isObject()||receipt.path("message_id").asText().isBlank()
                ||!source.path("deliveries").equals(savedState.path("deliveries"))
                ||!target.path("deliveries").isObject()||!target.path("deliveries").isEmpty()
                ||!target.path("quoted_package").isNull()||!target.path("link_package").isNull()
                ||!result.path("projection").path("quoted_package").isNull()||!result.path("projection").path("link_package").isNull()
                ||!result.path("projection").path("route_source").asText().equals("safe_negative_continuation")
                ||!result.path("projection").path("followup_complete").asBoolean()
                ||!target.path("route_source").equals(result.path("projection").path("route_source"))
                ||!target.path("followup_complete").asBoolean()
                ||!validContinuationFactMerge(command,saved.path("projection").path("sales_facts"),facts,analysis))return false;
        for(JsonNode update:analysis.path("updates")) {
            if(!update.path("source").asText().equals("current")||!update.path("status").asText().equals("answered"))continue;
            if(java.util.Set.of("refund_request","complaint_request","safety_issue","defer_purchase").contains(update.path("field").asText()))return false;
        }
        for(JsonNode update:analysis.path("updates"))
            if(java.util.Set.of("package_acceptance","package_choice","price_inquiry","price_objection","request_link").contains(update.path("field").asText())
                    &&update.path("status").asText().equals("answered")&&update.path("source").asText().equals("current")
                    &&validCurrentQuote(command,update))return true;
        return false;
    }

    private static boolean safeNegativeOffer(JsonNode projection) {
        return projection.path("route_source").asText().equals("safe_negative_continuation")
                &&projection.path("followup_complete").asBoolean()&&projection.path("offered_package").asText().equals("bottles_12")
                &&projection.path("package").equals(ConcernAnalysisContext.JSON.valueToTree(java.util.Map.of(
                    "id","bottles_12","courses",2,"days",24,"bottles",12,"unit_price",71,"original_total",1068,"total",852,"saving",216,"gift_boxes",1)));
    }

    private static boolean validCurrentQuote(ObjectNode command,JsonNode update) {
        String evidence=update.path("evidence").asText(),value=update.path("value").asText();
        return update.path("evidence").isTextual()&&update.path("value").isTextual()&&!value.isBlank()&&!evidence.isBlank()
                &&evidence.contains(value)&&command.path("context").path("new_customer_message").asText().contains(evidence);
    }

    /** Saved facts remain authoritative; changes must match this turn's analysis and its original quote. */
    private static boolean validContinuationFactMerge(ObjectNode command,JsonNode saved,JsonNode facts,JsonNode analysis) {
        for(var fields=saved.fieldNames();fields.hasNext();)if(!facts.has(fields.next()))return false;
        for(var fields=facts.fieldNames();fields.hasNext();) {
            String field=fields.next();JsonNode fact=facts.path(field);
            if(fact.equals(saved.path(field)))continue;
            JsonNode update=null;for(JsonNode candidate:analysis.path("updates"))if(candidate.path("field").asText().equals(field))update=candidate;
            if(update==null||!update.isObject())return false;
            if(update.path("source").asText().equals("current")) {
                if(!validCurrentQuote(command,update))return false;
            } else if(saved.has(field)||!validPriorQuote(command,update))return false;
            ObjectNode expected=(ObjectNode)update.deepCopy();expected.set("request_id",command.path("binding").path("request_id"));expected.set("through_seq",command.path("binding").path("through_seq"));
            if(!expected.equals(fact))return false;
        }
        return true;
    }

    private static boolean validPriorQuote(ObjectNode command,JsonNode update) {
        String source=update.path("source").asText(),evidence=update.path("evidence").asText(),value=update.path("value").asText();
        if(!source.matches("prior:[0-9]+")||!update.path("evidence").isTextual()||!update.path("value").isTextual()
                ||evidence.isBlank()||value.isBlank()||!evidence.contains(value))return false;
        try {
            JsonNode quote=command.path("context").path("prior_messages").path(Integer.parseInt(source.substring(6)));
            return quote.path("role").asText().equals("user")&&quote.path("content").asText().contains(evidence);
        } catch(NumberFormatException invalid){return false;}
    }

    private static boolean noPostUseDiscomfort(JsonNode facts) {
        JsonNode safety=facts.path("safety_issue"),detail=facts.path("feedback_detail");String status=safety.path("status").asText(),text=detail.path("value").asText();
        String unnegated=text.replaceAll("(?:没有任何|没有|没|无|未出现|不再)(?:新的|其他|用后|用药后)?(?:头晕|不舒服|不适|恶心|呕吐|过敏|加重|胃痛|胃疼|更痛|更疼)","");
        boolean reported=java.util.regex.Pattern.compile("头晕|不舒服|不适|恶心|呕吐|过敏|加重|更(?:痛|疼)|胃(?:痛|疼)").matcher(unnegated).find();
        boolean newer=detail.path("through_seq").isIntegralNumber()&&safety.path("through_seq").isIntegralNumber()
                &&detail.path("through_seq").asLong()>=safety.path("through_seq").asLong();
        if(status.equals("answered")||status.equals("unknown")||status.equals("refused")||reported&&(!status.equals("declined")||newer))return false;
        if(status.equals("declined"))return true;
        return java.util.Set.of("answered","declined").contains(detail.path("status").asText())
                &&java.util.regex.Pattern.compile("(?:没有任何|没有|没|无|未出现)(?:新的|其他|用后|用药后)?(?:不舒服|不适|不良反应)").matcher(text).find();
    }

    private static boolean validPreventiveCareFacts(ObjectNode command,JsonNode previous) {
        JsonNode projection=previous.path("projection");
        if(projection.path("sales_facts").path("safety_issue").path("status").asText().equals("answered")
                ||!projection.path("slots").path("symptoms").path("evidence").equals(projection.path("sales_facts").path("current_discomfort").path("evidence")))return false;
        for(String field:java.util.List.of("preventive_care_intent","current_discomfort","symptoms")) {
            JsonNode fact=projection.path(field.equals("symptoms")?"slots":"sales_facts").path(field);
            String evidence=fact.path("evidence").asText(),value=fact.path("value").asText();
            String expected=field.equals("current_discomfort")?"declined":"answered";
            if(!fact.path("status").asText().equals(expected)||evidence.isBlank()||value.isBlank()
                    ||!evidence.contains(value)||!hasCustomerQuote(command.path("context"),evidence))return false;
        }
        return true;
    }

    private static boolean validPreventiveCareReassessment(ObjectNode command,ObjectNode result,JsonNode previous) {
        if(!result.path("transition").path("reason").asText().equals("preventive_care_reassessment")
                ||!previous.path("projection").path("stage").asText().equals("reassess")
                ||!previous.path("projection").path("slots").equals(result.path("projection").path("slots"))
                ||!java.util.Set.of("continue","purchase","resume").contains(previous.path("analysis").path("control").asText()))return false;
        for(JsonNode update:previous.path("analysis").path("updates")) {
            String field=update.path("field").asText(),status=update.path("status").asText();
            boolean correction=java.util.Set.of("symptoms","current_discomfort").contains(field)&&status.equals("answered")
                    ||field.equals("diagnosis")&&java.util.Set.of("answered","unknown","declined").contains(status)
                    ||field.equals("preventive_care_intent")&&status.equals("declined");
            String evidence=update.path("evidence").asText(),value=update.path("value").asText();
            if(correction&&update.path("source").asText().equals("current")&&!evidence.isBlank()&&!value.isBlank()
                    &&evidence.contains(value)&&command.path("context").path("new_customer_message").asText().contains(evidence))return true;
        }
        return false;
    }

    private static boolean validConsultationPurchase(ObjectNode command,ObjectNode result,JsonNode previous,JsonNode facts) {
        String reason=result.path("transition").path("reason").asText();
        if(!java.util.Set.of("consultation_purchase_requested","first_use_introduction").contains(reason)
                ||facts.path("used_before").path("status").asText().equals("answered"))return false;
        if(previous.path("sop_id").asText().equals("first_use_other_medication")
                &&!previous.path("projection").path("product_introduced").asBoolean())return false;
        JsonNode analysis=previous.path("analysis");
        if(!java.util.Set.of("continue","purchase","resume").contains(analysis.path("control").asText()))return false;
        for(JsonNode update:analysis.path("updates"))
            if(update.path("field").asText().equals("used_before")&&update.path("status").asText().equals("answered"))return false;
        for(String blocker:java.util.List.of("safety_issue","defer_purchase"))
            if(facts.path(blocker).path("status").asText().equals("answered"))return false;
        boolean currentRequest=false,groundedRequest=false;
        for(JsonNode update:analysis.path("updates")) {
            if(!java.util.Set.of("recommendation_intent","product_ack","suitability_inquiry","price_inquiry","package_duration_inquiry","price_objection",
                    "package_choice","package_acceptance","quote_confirmation","request_link").contains(update.path("field").asText())
                    ||!update.path("status").asText().equals("answered")||!update.path("source").asText().equals("current"))continue;
            currentRequest=true;
            String evidence=update.path("evidence").asText(),value=update.path("value").asText();
            if(!value.isBlank()&&!evidence.isBlank()&&evidence.contains(value)
                    &&command.path("context").path("new_customer_message").asText().contains(evidence))groundedRequest=true;
        }
        return reason.equals("consultation_purchase_requested")?groundedRequest
                :!currentRequest&&unusedAfterIntake(command,previous,facts);
    }

    private static boolean unusedAfterIntake(ObjectNode command,JsonNode previous,JsonNode facts) {
        JsonNode projection=previous.path("projection"),unused=facts.path("used_before");
        String value=unused.path("value").asText(),evidence=unused.path("evidence").asText();
        if(!previous.path("sop_id").asText().equals(SOP_ID)
                ||!projection.path("phase").asText().equals("completed")
                ||!java.util.Set.of("complete","incomplete").contains(projection.path("outcome").asText())
                ||!unused.path("status").asText().equals("declined")
                ||value.isBlank()||evidence.isBlank()||!evidence.contains(value)
                ||!hasCustomerQuote(command.path("context"),evidence)
                ||java.util.List.of("不想说","不方便说","不愿说","不愿回答","不想回答","不说",
                        "不知道","不清楚","不确定","记不清","不记得","没印象","没有印象","不了解",
                        "如果","假如","假设","可能","也许")
                    .stream().anyMatch((value+evidence)::contains))return false;
        // Match the Python first-use transition without treating partial use as non-use.
        if(java.util.regex.Pattern.compile("(?:没(?:有)?|未|从未|不曾)(?:开始)?"
                    +"(?:使用过|服用过|用过|服过|吃过|喝过|使用|服用|用|吃|喝)"
                    +"(?!过|完|够|好|尽|出|到|上|多久|多长|几|多少|太久|很久|效)")
                .matcher(value).find())return true;
        JsonNode history=projection.path("slots").path("product_history");
        return java.util.Set.of("没有","没","无").contains(value.replaceAll("^[ \\t\\r\\n，,。.!！?？]+|[ \\t\\r\\n，,。.!！?？]+$",""))
                &&history.path("status").asText().equals("answered")
                &&history.path("value").asText().equals(value)
                &&history.path("evidence").asText().equals(evidence);
    }

    private static boolean validMedicationPurchase(ObjectNode command,ObjectNode result,JsonNode previous,JsonNode facts) {
        if(!result.path("transition").path("reason").asText().equals("other_medication_purchase_requested")
                ||!previous.path("projection").path("product_introduced").asBoolean()
                ||!command.path("saved").path("projection").path("product_introduced").asBoolean()
                ||!result.path("projection").path("stage").asText().equals("send_entry"))return false;
        JsonNode analysis=previous.path("analysis"),choice=null;
        if(!java.util.Set.of("continue","purchase","resume").contains(analysis.path("control").asText()))return false;
        for(String blocker:java.util.List.of("safety_issue","defer_purchase"))
            if(facts.path(blocker).path("status").asText().equals("answered"))return false;
        for(String field:java.util.List.of("package_choice","request_link")) {
            JsonNode found=null;
            for(JsonNode update:analysis.path("updates"))if(update.path("field").asText().equals(field))found=update;
            if(found==null||!found.path("status").asText().equals("answered")
                    ||!found.path("source").asText().equals("current"))return false;
            String evidence=found.path("evidence").asText(),value=found.path("value").asText();
            if(value.isBlank()||evidence.isBlank()||!evidence.contains(value)
                    ||!command.path("context").path("new_customer_message").asText().contains(evidence))return false;
            if(field.equals("package_choice"))choice=found;
        }
        JsonNode selected=result.path("projection").path("package");
        int bottles=selected.path("bottles").asInt(-1);
        if(!selected.isObject()||!java.util.Set.of(1,2,3,6,12,18,24,30,36,42).contains(bottles)
                ||!selected.path("id").asText().equals("bottles_"+bottles))return false;
        String quantity=choice.path("value").asText();
        if(java.util.regex.Pattern.compile("[0-9一二两三四五六七八九十]+\\s*(?:到|至|[-~—])|[0-9]+\\.[0-9]+|(?<![0-9])-[0-9]").matcher(quantity).find())return false;
        java.util.regex.Matcher matcher=java.util.regex.Pattern.compile("([0-9零一二两三四五六七八九十]+)\\s*(个)?\\s*(疗程|瓶|盒)").matcher(quantity);
        java.util.Set<Integer> quantities=new java.util.HashSet<>();
        while(matcher.find()) {
            String number=matcher.group(1).replace('两','二');int n;
            try {n=Integer.parseInt(number);}
            catch(NumberFormatException ignored) {
                String digits="零一二三四五六七八九";int ten=number.indexOf('十');
                if(ten>=0) {
                    if(number.length()>3||number.lastIndexOf('十')!=ten||ten>1||number.length()-ten>2)return false;
                    int left=ten==0?1:digits.indexOf(number.charAt(0));
                    int right=ten==number.length()-1?0:digits.indexOf(number.charAt(ten+1));
                    if(left<0||right<0)return false;n=left*10+right;
                } else {
                    n=0;for(char digit:number.toCharArray()){int d=digits.indexOf(digit);if(d<0)return false;n=n*10+d;}
                }
            }
            quantities.add(matcher.group(3).equals("疗程")?n*6:n);
        }
        return quantities.size()==1&&quantities.contains(bottles);
    }

    private static boolean hasCustomerQuote(JsonNode context,String evidence) {
        if(context.path("new_customer_message").asText().contains(evidence))return true;
        for(JsonNode row:context.path("prior_messages"))
            if(row.path("role").asText().equals("user")&&row.path("content").asText().contains(evidence))return true;
        return false;
    }

    static ObjectNode context(String original,String current,JsonNode analyses) throws IOException {
        String normalized=EmotionContext.query(original,current);
        ObjectNode input=(ObjectNode)ConcernAnalysisContext.JSON.readTree(normalized.substring(normalized.indexOf('{')));
        JsonNode facts=ConcernAnalysisContext.JSON.readTree(original.substring(original.indexOf('{')));
        ObjectNode safeFacts=((ObjectNode)facts).deepCopy();safeFacts.remove("prior_messages");safeFacts.remove("new_customer_message");
        // EmotionContext normalizes roles/content and intentionally omits sequence IDs.
        // Retain original identity here for the unanswered-message evidence whitelist.
        for(int i=0;i<input.path("prior_messages").size();i++){
            JsonNode source=facts.path("prior_messages").path(i);
            if(source.path("seq").isIntegralNumber())((ObjectNode)input.path("prior_messages").path(i)).set("seq",source.path("seq"));
        }
        if(facts.path("interrupted_customer_messages").isArray())input.set("interrupted_customer_messages",facts.path("interrupted_customer_messages").deepCopy());
        safeFacts.remove("interrupted_customer_messages");
        input.set("business_facts",safeFacts);input.set("analyses",analyses);
        return input;
    }

    static String diagnosticReference(ObjectNode command) {
        try {
            String key=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(command.path("binding").toString().getBytes(StandardCharsets.UTF_8)));
            return Path.of(System.getProperty("sales.reception.diagnostics", ".agentscope/reception-diagnostics"),key+".jsonl").toString();
        } catch(java.security.NoSuchAlgorithmException impossible) { throw new IllegalStateException(impossible); }
    }

    private static void diagnostic(Path path,String event,long started,Integer exitCode) {
        if(path==null)return;
        try {
            ObjectNode row=ConcernAnalysisContext.JSON.createObjectNode().put("version","reception-diagnostics-v1")
                    .put("source","java").put("at",Instant.now().toString()).put("event",event).put("stage","process")
                    .put("elapsed_ms",TimeUnit.NANOSECONDS.toMillis(System.nanoTime()-started));
            if(exitCode!=null)row.put("exit_code",exitCode);
            Files.writeString(path,row.toString()+"\n",StandardCharsets.UTF_8,StandardOpenOption.APPEND);
        } catch(IOException ignored) { System.err.println("Reception diagnostic write failed"); }
    }

    static long drain(Path path,long offset,Consumer<ObjectNode> observer) {
        if(path==null)return offset;
        try(RandomAccessFile file=new RandomAccessFile(path.toFile(),"r")) {
            file.seek(offset);
            while(file.getFilePointer()<file.length()) {
                long begin=file.getFilePointer();String line=file.readLine();long next=file.getFilePointer();
                if(line==null)break;
                file.seek(next-1);boolean complete=file.read()=='\n';file.seek(next);
                if(!complete)return begin;
                offset=next;
                if(line.length()>65536)continue;
                try{JsonNode row=ConcernAnalysisContext.JSON.readTree(line);if(row instanceof ObjectNode object)observer.accept(object);}
                catch(IOException|RuntimeException ignored){System.err.println("Python event projection skipped invalid diagnostic record");}
            }
        }catch(IOException ignored){System.err.println("Python event projection could not read diagnostic file");}
        return offset;
    }

    private static ObjectNode invoke(ObjectNode command,Consumer<ObjectNode> observer,ActiveRun active) throws IOException {
        Path python=Path.of(System.getProperty("sales.sop.python",".tools/sop-venv/bin/python"));
        if(!Files.isExecutable(python))throw new IOException("python_reception_runtime_missing: install scripts/requirements-sop.txt into .tools/sop-venv");
        Path output=Files.createTempFile("python-reception-",".json"),error=Files.createTempFile("python-reception-",".log");
        Process process=null;
        Path diagnostics=null;long started=System.nanoTime();long diagnosticOffset=0;
        try {
            ProcessBuilder builder=new ProcessBuilder(python.toString(),"scripts/reception_agent.py")
                    .redirectOutput(output.toFile()).redirectError(error.toFile());
            if(command.path("action").asText().equals("reply")||command.path("action").asText().equals("prepare")
                    ||command.path("action").asText().equals("reply_prepared")) {
                diagnostics=Path.of(diagnosticReference(command)).toAbsolutePath();
                try {
                    Files.createDirectories(diagnostics.getParent());
                    if(!Files.exists(diagnostics))Files.createFile(diagnostics);
                    try { Files.setPosixFilePermissions(diagnostics,PosixFilePermissions.fromString("rw-------")); }
                    catch(UnsupportedOperationException ignored) { }
                    builder.environment().put("SALES_RECEPTION_DIAGNOSTIC_PATH",diagnostics.toString());
                } catch(IOException diagnosticFailure) {
                    diagnostics=null;builder.environment().remove("SALES_RECEPTION_DIAGNOSTIC_PATH");
                    System.err.println("Reception diagnostic setup failed");
                }
            } else builder.environment().remove("SALES_RECEPTION_DIAGNOSTIC_PATH");
            if(diagnostics!=null)diagnosticOffset=Files.size(diagnostics);
            diagnostic(diagnostics,"process_started",started,null);
            process=builder.start();
            var stdin=process.getOutputStream();
            stdin.write((command.toString()+"\n").getBytes(StandardCharsets.UTF_8));stdin.flush();
            active.attach(process);
            long deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(240);
            while(!process.waitFor(150,TimeUnit.MILLISECONDS)) {
                diagnosticOffset=drain(diagnostics,diagnosticOffset,observer);
                if(active.cancellationExpired()){process.destroyForcibly();diagnostic(diagnostics,"process_interrupt_timeout",started,null);throw new IOException("python_reception_interrupted");}
                if(System.nanoTime()>deadline){process.destroyForcibly();diagnostic(diagnostics,"process_timeout",started,null);drain(diagnostics,diagnosticOffset,observer);throw new IOException("python_reception_timeout");}
            }
            diagnostic(diagnostics,"process_exited",started,process.exitValue());
            drain(diagnostics,diagnosticOffset,observer);
            if(active.interrupted()){diagnostic(diagnostics,"process_interrupted",started,process.exitValue());throw new IOException("python_reception_interrupted");}
            JsonNode result=ConcernAnalysisContext.JSON.readTree(Files.readString(output));
            // Return error codes only. Model/provider diagnostics may contain customer data or credentials.
            if(process.exitValue()!=0 || result==null || !result.isObject() || result.has("error"))
                throw new IOException("python_reception_process_failed");
            return (ObjectNode)result;
        } catch(InterruptedException interrupted){
            Thread.currentThread().interrupt();if(process!=null)process.destroyForcibly();diagnostic(diagnostics,"process_interrupted",started,null);drain(diagnostics,diagnosticOffset,observer);throw new IOException("python_reception_interrupted",interrupted);
        } finally {Files.deleteIfExists(output);Files.deleteIfExists(error);}
    }
}
