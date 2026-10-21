package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import static local.sales.RoundScoreHarnessContractCheck.*;
import static local.sales.PythonReceptionTransitionContractCheck.*;

/** Isolated purchase-question protocol checks; never calls a model or business API. */
public final class PythonReceptionPurchaseQuestionContractCheck {
    private static final String[] PURCHASE_SOPS = {
            "first_use_recommendation", "first_consultation_purchase",
            "repurchase_positive_feedback", "first_use_other_medication"};
    private static final String[] MILESTONES = {
            "offered_package", "quoted_package", "accepted_package", "link_package", "general_entry_delivered"};

    public static void main(String[] args) throws Exception {
        sameSopStages();
        durationTransitionEvidence();
        nativePreparedFences(null);
        if (args.length > 0) nativeBoundary(Path.of(args[0]));
        System.out.println("PythonReceptionPurchaseQuestionContractCheck passed: new same-SOP stages, "
                + "current duration transition evidence, prepared binding/hash/projection fences; no model/business calls.");
    }

    private static void sameSopStages() throws Exception {
        ObjectNode binding = obj("scope", "purchase-question-contract", "conversation_id", "synthetic",
                "request_id", "question", "through_seq", 4);
        for (String sop : PURCHASE_SOPS) {
            for (String stage : new String[]{"answer_package_duration", "send_general_entry", "wait_general_entry"}) {
                ObjectNode result = envelope(sop, "purchase-run", binding);
                result.withObject("run_state").put("phase", "awaiting");
                result.withObject("projection").put("phase", "awaiting").put("stage", stage)
                        .put("resume_stage", "wait_order").putNull("link_package")
                        .putNull("quoted_package").putNull("accepted_package")
                        .put("general_entry_delivered", stage.equals("wait_general_entry"))
                        .set("answer_package", obj("id", "bottles_18", "bottles", 18, "courses", 3, "days", 36));
                ObjectNode prepared = preparation(result);
                ObjectNode command = obj("action", "prepare", "binding", binding, "sop_id", sop,
                        "sop_version", "1", "saved", null);
                accepts(command, prepared);
                command.put("action", "reply_prepared").set("prepared", prepared);
                accepts(command, result);
                originalBindingFences(command, result);
                command.put("action", "delivered").set("saved", result);
                accepts(command, result);
            }
        }
    }

    private static ObjectNode preparation(ObjectNode result) {
        ObjectNode prepared = result.deepCopy();
        prepared.putNull("reply_text").put("prepared_version", PythonReception.PREPARATION_VERSION)
                .put("prepared_context_hash", "fixture-only").put("prepared_saved_hash", "fixture-only");
        prepared.set("prepared_binding", prepared.path("binding").deepCopy());
        return prepared;
    }

    private static void originalBindingFences(ObjectNode command, ObjectNode result) throws Exception {
        for (String container : new String[]{"binding", "prepared_binding"}) {
            for (String field : new String[]{"scope", "conversation_id", "request_id", "through_seq"}) {
                ObjectNode bad = command.deepCopy();
                ((ObjectNode) bad.path("prepared").path(container)).put(field, "changed");
                AtomicInteger calls = new AtomicInteger();
                try {
                    new PythonReception(ignored -> { calls.incrementAndGet(); return result.deepCopy(); }).run(bad);
                    throw new AssertionError("prepared original binding accepted: " + container + "." + field);
                } catch (IOException expected) {
                    check(expected.getMessage().equals("python_reception_preparation_mismatch"), "binding mismatch error");
                    check(calls.get() == 0, "changed binding rejected before Python runner");
                }
            }
        }
    }

    private static void durationTransitionEvidence() throws Exception {
        ObjectNode binding = obj("scope", "purchase-question-contract", "conversation_id", "synthetic",
                "request_id", "duration", "through_seq", 4);
        String text = "3个疗程可以吃多久";
        for (String source : new String[]{PythonReception.SOP_ID, FIRST_USE, "first_use_other_medication"}) {
            ObjectNode result = PythonReceptionConsultationPurchaseContractCheck.purchaseResult(
                    source, binding, "package_duration_inquiry");
            ObjectNode update = (ObjectNode) result.path("previous_sop_run").path("analysis").path("updates").get(0);
            update.put("value", text).put("evidence", text);
            result.withObject("projection").put("stage", "answer_package_duration").putNull("link_package");
            ObjectNode saved = ((ObjectNode) result.path("previous_sop_run")).deepCopy();
            saved.withObject("binding").put("request_id", "prior").put("through_seq", 2);
            ObjectNode command = obj("action", "reply", "binding", binding, "sop_id", source, "sop_version", "1",
                    "saved", saved, "context", obj("new_customer_message", text, "prior_messages", new ObjectNode[0]));
            accepts(command, result);
            for (String mutation : new String[]{"prior", "declined", "invented", "missing"}) {
                ObjectNode bad = result.deepCopy();
                ObjectNode fact = (ObjectNode) bad.path("previous_sop_run").path("analysis").path("updates").get(0);
                switch (mutation) {
                    case "prior" -> fact.put("source", "prior:0");
                    case "declined" -> fact.put("status", "declined");
                    case "invented" -> fact.put("value", "编造").put("evidence", "编造");
                    case "missing" -> bad.withObject("previous_sop_run").withObject("analysis").withArray("updates").removeAll();
                }
                rejects(command, bad, "duration transition requires current customer evidence: " + mutation);
            }
        }
    }

    /** Real SOPEngine output is accepted by Java; milestone semantics are checked on recorded native states. */
    private static void nativeBoundary(Path fixture) throws Exception {
        JsonNode document = ConcernAnalysisContext.JSON.readTree(Files.readString(fixture));
        check(document.path("status").asText().equals("passed"), "native fixture status");
        check(document.path("rows").isArray() && !document.path("rows").isEmpty(), "native fixture rows");
        Set<String> stages = new HashSet<>(), actions = new HashSet<>();
        ObjectNode nativePrepared = null;
        int count = 0;
        for (JsonNode row : document.path("rows")) {
            check(row.path("command").isObject() && row.path("result").isObject(), "native command/result envelope");
            ObjectNode command = (ObjectNode) row.path("command"), result = (ObjectNode) row.path("result");
            try { accepts(command, result); }
            catch (Exception failure) { throw new AssertionError("native envelope rejected at row " + count, failure); }
            String action = command.path("action").asText(), stage = result.path("projection").path("stage").asText();
            stages.add(stage); actions.add(action);
            if (action.equals("reply_prepared") && nativePrepared == null) nativePrepared = command;
            if (action.equals("delivered")) {
                JsonNode before = command.path("saved").path("projection"), after = result.path("projection");
                if (before.path("stage").asText().equals("answer_package_duration")) {
                    for (String field : MILESTONES)
                        check(before.path(field).equals(after.path(field)), "duration receipt preserves " + field);
                }
                if (before.path("stage").asText().equals("send_general_entry")) {
                    check(after.path("general_entry_delivered").asBoolean(), "general entry consumes its own receipt");
                    check(after.path("link_package").isNull(), "general entry receipt never selects a package");
                    for (String field : new String[]{"quoted_package", "accepted_package"})
                        check(before.path(field).equals(after.path(field)), "general entry receipt preserves " + field);
                }
            }
            count++;
        }
        check(stages.containsAll(Set.of("answer_package_duration", "send_general_entry")), "native question/general-entry stages");
        check(actions.containsAll(Set.of("prepare", "reply_prepared", "delivered")), "native split preparation and delivery");
        check(nativePrepared != null, "native preparation available for rejection checks");
        nativePreparedFences(nativePrepared);
        System.out.println("Native SOPEngine -> Java purchase-question boundary passed: " + count + " envelopes from " + fixture);
    }

    /** Hashes belong to Python validate_prepared, so exercise that implementation instead of a Java stub. */
    private static void nativePreparedFences(ObjectNode command) throws Exception {
        String source = """
                import asyncio, copy, json, sys
                sys.path.insert(0, 'scripts')
                from agentscope.state import AgentState
                from intake_sop import REGISTRY
                from reception_agent import handle, validate_prepared
                data = json.load(sys.stdin)
                async def analysis_only(stage, prompt, value, saved):
                    assert stage == 'analysis', 'contract forbids model/reply calls'
                    return dict(updates=[], control='continue', control_evidence=None, optional_question=None), AgentState().model_dump(mode='json')
                if data is None:
                    data = dict(action='prepare', binding=dict(scope='purchase-question-contract', conversation_id='synthetic', request_id='hash-fences', through_seq=1), saved=None,
                                sop_id='first_consultation', sop_version='1', has_customer_message=True, context=dict(prior_messages=[], new_customer_message='你好'))
                    prepared = asyncio.run(handle(data, analysis_only))
                    data.update(action='reply_prepared', prepared=prepared)
                definition = REGISTRY[(data['sop_id'], data['sop_version'])]
                assert validate_prepared(data, definition) == data['prepared'], 'native preparation was not valid before mutation'
                calls = []
                async def forbidden(*args):
                    calls.append(True)
                    raise AssertionError('contract forbids model calls')
                cases = [('prepared_context_hash', 'Prepared customer context mismatch'),
                         ('prepared_saved_hash', 'Prepared saved state mismatch'),
                         ('projection', 'Prepared SOP projection mismatch')]
                for key, message in cases:
                    changed = copy.deepcopy(data)
                    changed['prepared'][key] = {} if key == 'projection' else 'tampered'
                    try:
                        asyncio.run(handle(changed, forbidden))
                    except ValueError as error:
                        assert str(error) == message, str(error)
                    else:
                        raise AssertionError('prepared mutation accepted: ' + key)
                assert not calls, 'invalid preparation reached reply/model'
                print(json.dumps(dict(status='passed', checks=len(cases), model_calls=len(calls))))
                """;
        Path python = Path.of(System.getProperty("sales.sop.python", ".tools/sop-venv/bin/python"));
        check(Files.isExecutable(python), "Python SOP runtime available");
        ProcessBuilder builder = new ProcessBuilder(python.toString(), "-c", source);
        builder.environment().remove("SALES_RECEPTION_DIAGNOSTIC_PATH");
        builder.environment().put("PYTHONDONTWRITEBYTECODE", "1");
        Process process = builder.start();
        process.getOutputStream().write((command == null ? "null" : command.toString()).getBytes(StandardCharsets.UTF_8));
        process.getOutputStream().close();
        if (!process.waitFor(60, TimeUnit.SECONDS)) {
            process.destroyForcibly();
            throw new AssertionError("native prepared validation timed out");
        }
        String output = new String(process.getInputStream().readAllBytes(), StandardCharsets.UTF_8);
        String errors = new String(process.getErrorStream().readAllBytes(), StandardCharsets.UTF_8);
        check(process.exitValue() == 0, "native prepared validation failed: " + errors);
        JsonNode report = ConcernAnalysisContext.JSON.readTree(output);
        check(report.path("status").asText().equals("passed") && report.path("checks").asInt() == 3
                && report.path("model_calls").asInt(-1) == 0, "native prepared fences reject before model");
    }
}
