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
    static final String SOP_ID = "first_consultation";
    static final String SOP_VERSION = "1";
    @FunctionalInterface interface Runner { ObjectNode run(ObjectNode command) throws Exception; }
    private final Runner runner;
    private boolean observedRuntime;
    PythonReception(Runner runner) { this.runner = runner; }
    static PythonReception nativeRuntime() { PythonReception runtime=new PythonReception(command -> invoke(command,row -> {})); runtime.observedRuntime=true; return runtime; }

    ObjectNode run(ObjectNode command) throws IOException { return run(command,row -> {}); }

    ObjectNode run(ObjectNode command,Consumer<ObjectNode> observer) throws IOException {
        try {
            String action=command.path("action").asText();
            if(action.equals("reply_prepared") && (!command.path("prepared").path("prepared_version").asText().equals(PREPARATION_VERSION)
                    || !command.path("prepared").path("binding").equals(command.path("binding"))
                    || !command.path("prepared").path("prepared_binding").equals(command.path("binding"))))
                throw new IOException("python_reception_preparation_mismatch");
            ObjectNode result=observedRuntime?invoke(command.deepCopy(),observer):runner.run(command.deepCopy());
            if(command.path("action").asText().equals("inspect"))return result;
            if(result==null || !result.path("engine").asText().equals("agentscope.sop.SOPEngine")
                    || !result.path("sdk_version").asText().equals("2.0.9") || !result.path("version").asText().equals(VERSION)
                    || !result.path("binding").equals(command.path("binding"))
                    || !validSopIdentity(command,result)
                    || !result.path("run_state").isObject() || !result.path("projection").isObject())
                throw new IOException("python_reception_binding_or_version_mismatch");
            if(action.equals("prepare") && (!result.path("prepared_version").asText().equals(PREPARATION_VERSION)
                    || !result.path("prepared_binding").equals(command.path("binding")) || !result.path("reply_text").isNull()))
                throw new IOException("python_reception_preparation_mismatch");
            if((action.equals("reply")||action.equals("reply_prepared"))
                    && (!result.path("reply_text").isTextual() || result.path("reply_text").asText().isBlank()
                    || result.path("reply_text").asText().length()>8000))throw new IOException("invalid_python_reception_reply");
            return result;
        } catch(IOException failure) { throw failure; }
        catch(Exception failure) { throw new IOException("python_reception_failed",failure); }
    }

    /** Validate evidence-backed SOP transitions while preserving the source run. */
    private static boolean validSopIdentity(ObjectNode command,ObjectNode result) {
        if(result.path("sop_id").asText().equals(command.path("sop_id").asText())
                && result.path("sop_version").asText().equals(command.path("sop_version").asText())) {
            JsonNode source=command.path("action").asText().equals("reply_prepared")?command.path("prepared"):command.path("saved");
            if(!result.has("transition")&&!result.has("previous_sop_run"))return !source.has("transition")&&!source.has("previous_sop_run");
            return java.util.Set.of("repurchase_positive_feedback","consultation_negative_feedback","first_use_recommendation","first_use_other_medication","internet_hospital_referral","consultation_unknown_diagnosis","first_consultation_purchase","preventive_care_consultation",SOP_ID).contains(result.path("sop_id").asText())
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
        boolean negative=targetId.equals("consultation_negative_feedback");
        boolean firstUse=targetId.equals("first_use_recommendation");
        boolean medication=targetId.equals("first_use_other_medication");
        boolean referral=targetId.equals("internet_hospital_referral");
        boolean unknownDiagnosis=targetId.equals("consultation_unknown_diagnosis");
        boolean preventiveCare=targetId.equals("preventive_care_consultation");
        boolean reassessment=sourceId.equals("preventive_care_consultation")&&targetId.equals(SOP_ID);
        boolean consultationPurchase=targetId.equals("first_consultation_purchase");
        boolean repurchaseNegative=negative&&sourceId.equals("repurchase_positive_feedback");
        boolean activePurchaseSource=consultationPurchase&&java.util.Set.of("first_use_recommendation","first_use_other_medication").contains(sourceId);
        boolean medicationPurchase=firstUse&&sourceId.equals("first_use_other_medication");
        boolean allowedSource=reassessment|| (consultationPurchase?java.util.Set.of(SOP_ID,"first_use_recommendation","first_use_other_medication").contains(sourceId)
                :medication?java.util.Set.of(SOP_ID,"first_use_recommendation","first_consultation_purchase").contains(sourceId):medicationPurchase||repurchaseNegative||sourceId.equals(SOP_ID));
        if(!java.util.Set.of("prepare","reply","reply_prepared").contains(action)
                || !allowedSource
                || !command.path("sop_version").asText().equals(SOP_VERSION)
                || !(negative||firstUse||medication||referral||unknownDiagnosis||preventiveCare||reassessment||consultationPurchase||targetId.equals("repurchase_positive_feedback"))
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
                ||(!reassessment&&!medication&&!medicationPurchase&&!activePurchaseSource&&!repurchaseNegative&&(!previous.path("run_state").path("phase").asText().equals("completed")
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
        if(preventiveCare) {
            if(!transition.path("reason").asText().equals("preventive_care_confirmed")
                    ||!previous.path("projection").path("phase").asText().equals("completed")
                    ||!validPreventiveCareFacts(command,previous)
                    ||!previous.path("projection").path("slots").equals(result.path("projection").path("slots")))return false;
        } else if(sourceId.equals(SOP_ID)&&validPreventiveCareFacts(command,previous))return false;
        if(reassessment&&!validPreventiveCareReassessment(command,result,previous))return false;
        if(targetId.equals("repurchase_positive_feedback")) {
            for(String blocker:java.util.List.of("negative_feedback","safety_issue","defer_purchase"))
                if(facts.path(blocker).path("status").asText().equals("answered"))return false;
            if(facts.path("positive_feedback").path("status").asText().equals("declined")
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
        for(String field:consultationPurchase||unknownDiagnosis||preventiveCare||reassessment?java.util.List.<String>of():referral?java.util.List.of("disease_referral")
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
        if(!result.path("transition").path("reason").asText().equals("consultation_purchase_requested")
                ||facts.path("used_before").path("status").asText().equals("answered"))return false;
        if(previous.path("sop_id").asText().equals("first_use_other_medication")
                &&!previous.path("projection").path("product_introduced").asBoolean())return false;
        JsonNode analysis=previous.path("analysis");
        if(!java.util.Set.of("continue","purchase","resume").contains(analysis.path("control").asText()))return false;
        for(JsonNode update:analysis.path("updates"))
            if(update.path("field").asText().equals("used_before")&&update.path("status").asText().equals("answered"))return false;
        for(String blocker:java.util.List.of("safety_issue","defer_purchase"))
            if(facts.path(blocker).path("status").asText().equals("answered"))return false;
        for(JsonNode update:analysis.path("updates")) {
            if(!java.util.Set.of("recommendation_intent","product_ack","suitability_inquiry","price_inquiry","price_objection",
                    "package_choice","package_acceptance","quote_confirmation","request_link").contains(update.path("field").asText())
                    ||!update.path("status").asText().equals("answered")||!update.path("source").asText().equals("current"))continue;
            String evidence=update.path("evidence").asText(),value=update.path("value").asText();
            if(!value.isBlank()&&!evidence.isBlank()&&evidence.contains(value)
                    &&command.path("context").path("new_customer_message").asText().contains(evidence))return true;
        }
        return false;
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

    private static ObjectNode invoke(ObjectNode command,Consumer<ObjectNode> observer) throws IOException {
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
            try(var stdin=process.getOutputStream()){stdin.write(command.toString().getBytes(StandardCharsets.UTF_8));}
            long deadline=System.nanoTime()+TimeUnit.SECONDS.toNanos(240);
            while(!process.waitFor(150,TimeUnit.MILLISECONDS)) {
                diagnosticOffset=drain(diagnostics,diagnosticOffset,observer);
                if(System.nanoTime()>deadline){process.destroyForcibly();diagnostic(diagnostics,"process_timeout",started,null);drain(diagnostics,diagnosticOffset,observer);throw new IOException("python_reception_timeout");}
            }
            diagnostic(diagnostics,"process_exited",started,process.exitValue());
            drain(diagnostics,diagnosticOffset,observer);
            if(Files.size(output)>16_000_000)throw new IOException("python_reception_output_too_large");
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
