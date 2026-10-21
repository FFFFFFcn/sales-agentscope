package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.PosixFilePermissions;
import java.util.Comparator;
import java.util.List;

/** Real JSON/SDK boundary with a synthetic model runner; no model or business requests. */
public final class PythonReceptionJsonBoundaryContractCheck {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final String BODY = "合成回复：腰痛持续多久了？";
    private static int assertions;

    private static void check(boolean condition, String message) {
        assertions++;
        if (!condition) throw new AssertionError(message);
    }

    private static ObjectNode obj(Object... values) {
        ObjectNode value = JSON.createObjectNode();
        for (int i = 0; i < values.length; i += 2) value.set((String) values[i], JSON.valueToTree(values[i + 1]));
        return value;
    }

    private static ObjectNode command(String request, Number sequence, Number revision, Number control, Number businessControl) {
        ObjectNode binding = obj("scope", "json-boundary-fixture", "customer_id", "synthetic-customer",
                "conversation_id", "synthetic-conversation", "request_id", request,
                "through_seq", sequence, "input_revision", revision, "control_version", control,
                "business_control_version", businessControl,
                "covered_customer_message_ids", List.of("synthetic-message"));
        return obj("action", "prepare", "binding", binding, "saved", null,
                "sop_id", "first_consultation", "sop_version", "1", "has_customer_message", true,
                "context", obj("new_customer_message", "我腰痛啊", "prior_messages", List.of(),
                        "business_facts", obj(), "analyses", obj()));
    }

    private static ObjectNode smallCommand(String request) {
        return command(request, 2L, 1L, 1L, 1);
    }

    private static ObjectNode replyCommand(ObjectNode prepareCommand, ObjectNode prepared) {
        ObjectNode reply = prepareCommand.deepCopy();
        reply.put("action", "reply_prepared");
        reply.set("prepared", prepared.deepCopy());
        ((ObjectNode) reply.path("context")).set("analyses", obj("fixture_factor", obj("value", "joined-current-factor")));
        return reply;
    }

    private static void rejected(PythonReception runtime, ObjectNode command, String code, String message) throws Exception {
        try {
            runtime.run(command);
        } catch (IOException failure) {
            check(code.equals(failure.getMessage()), message + ": expected " + code + ", got " + failure.getMessage());
            return;
        }
        throw new AssertionError(message + ": invalid result was accepted");
    }

    private static void roundTrip(PythonReception runtime, ObjectNode command) throws Exception {
        String original = command.toString();
        ObjectNode prepared = runtime.run(command);
        check(command.toString().equals(original), "transport normalization leaves caller data unchanged");
        check(prepared.path("prepared_version").asText().equals(PythonReception.PREPARATION_VERSION), "real Python preparation envelope");
        check(prepared.path("reply_text").isNull(), "prepare does not create a public reply");
        check(prepared.path("sop_state_usable").asBoolean(), "real prepared SOPEngine state is usable");
        check(prepared.path("analysis_result").path("projection_status").asText().equals("projected"), "synthetic customer analysis passes real evidence projection");
        check(prepared.path("projection").path("slots").path("location").path("value").asText().equals("腰"), "real native SOP retains grounded customer location");
        JsonNode transportedBinding = JSON.readTree(command.path("binding").toString());
        check(transportedBinding.equals(prepared.path("binding")) && transportedBinding.equals(prepared.path("prepared_binding")), "real Python preserves every transported binding field");
        for (String field : List.of("through_seq", "input_revision", "control_version", "business_control_version")) {
            check(prepared.path("binding").path(field).isIntegralNumber()
                    && prepared.path("binding").path(field).bigIntegerValue().equals(command.path("binding").path(field).bigIntegerValue()), "integer value is exact after prepare: " + field);
        }
        ObjectNode reply = runtime.run(replyCommand(command, prepared));
        check(reply.path("reply_result_version").asText().equals(PythonReception.REPLY_RESULT_VERSION), "real Python returns current reply protocol");
        check(reply.path("reply_text").asText().equals(BODY), "real reply_prepared transports complete synthetic public text");
        check(reply.path("sop_state_usable").asBoolean(), "real reply_prepared SOPEngine state is usable");
        check(reply.path("sop_run_id").equals(prepared.path("sop_run_id")), "reply_prepared retains original SOP run");
        check(transportedBinding.equals(reply.path("binding")), "reply_prepared retains exact host binding");
    }

    private static void invalidReturnedBindings(PythonReception runtime) throws Exception {
        for (String fault : List.of("scope", "request_id", "conversation_id", "input_revision", "through_seq",
                "control_version", "business_control_version", "missing_revision", "missing_scope", "string_revision", "float_revision")) {
            ObjectNode command = smallCommand("return-" + fault);
            ((ObjectNode) command.path("context")).put("_json_boundary_fault", fault);
            rejected(runtime, command, "python_reception_binding_or_version_mismatch", "changed or mistyped returned binding is rejected: " + fault);
        }
    }

    private static void invalidPreparedBindings(PythonReception runtime) throws Exception {
        ObjectNode command = smallCommand("prepared-fences"), prepared = runtime.run(command);
        for (String bindingField : List.of("binding", "prepared_binding")) {
            for (String field : List.of("scope", "request_id", "conversation_id", "input_revision", "through_seq")) {
                ObjectNode reply = replyCommand(command, prepared);
                ObjectNode changed = (ObjectNode) reply.path("prepared").path(bindingField);
                if (field.equals("input_revision") || field.equals("through_seq")) changed.put(field, changed.path(field).asLong() + 1);
                else changed.put(field, "foreign-" + field);
                rejected(runtime, reply, "python_reception_preparation_mismatch", "prepared identity change is rejected: " + bindingField + "." + field);
            }
        }
        for (String fault : List.of("missing", "string", "float")) {
            ObjectNode reply = replyCommand(command, prepared);
            ObjectNode binding = (ObjectNode) reply.path("prepared").path("prepared_binding");
            if (fault.equals("missing")) binding.remove("input_revision");
            else if (fault.equals("string")) binding.put("input_revision", "1");
            else binding.put("input_revision", 1.0);
            rejected(runtime, reply, "python_reception_preparation_mismatch", "prepared integer is not interchangeable with " + fault);
        }
        ObjectNode wrongPreparedVersion = replyCommand(command, prepared);
        ((ObjectNode) wrongPreparedVersion.path("prepared")).put("prepared_version", "foreign-preparation-version");
        rejected(runtime, wrongPreparedVersion, "python_reception_preparation_mismatch", "prepared protocol version remains mandatory");
        ObjectNode wrongHash = replyCommand(command, prepared);
        ((ObjectNode) wrongHash.path("prepared")).put("prepared_context_hash", "invalid-context-hash");
        rejected(runtime, wrongHash, "python_reception_process_failed", "real Python still rejects altered prepared customer-context hash");
    }

    private static void invalidProtocols(PythonReception runtime) throws Exception {
        ObjectNode wrongSdk = smallCommand("wrong-sdk");
        ((ObjectNode) wrongSdk.path("context")).put("_json_boundary_fault", "sdk_version");
        rejected(runtime, wrongSdk, "python_reception_binding_or_version_mismatch", "SDK version remains mandatory");
        for (String fault : List.of("reply_protocol", "missing_reply_protocol")) {
            ObjectNode command = smallCommand("wrong-" + fault);
            ((ObjectNode) command.path("context")).put("_json_boundary_fault", fault);
            ObjectNode prepared = runtime.run(command);
            rejected(runtime, replyCommand(command, prepared), "python_reception_reply_protocol_mismatch", "reply protocol remains mandatory: " + fault);
        }
    }

    private static String shellQuote(String value) { return "'" + value.replace("'", "'\"'\"'") + "'"; }

    private static Path driver(Path directory, Path python) throws IOException {
        Path script = directory.resolve("synthetic-reception-driver.py");
        Files.writeString(script, """
                import sys
                from pathlib import Path
                sys.dont_write_bytecode = True
                sys.path.insert(0, str(Path(sys.argv[1]).resolve().parent))
                import reception_agent as reception
                from agentscope.state import AgentState

                async def fixed_runner(stage, prompt, data, saved):
                    if stage == 'analysis':
                        value = dict(updates=[dict(field='location', status='answered', value='腰',
                                     evidence='我腰痛啊', source='current')], control='continue',
                                     control_evidence=None, optional_question=None)
                    elif stage == 'reply':
                        assert data['analyses']['fixture_factor']['value'] == 'joined-current-factor'
                        value = '合成回复：腰痛持续多久了？'
                    else:
                        raise AssertionError('Unexpected model stage')
                    return value, AgentState().model_dump(mode='json')

                real_handle = reception.handle
                async def controlled_handle(payload, runner=None):
                    result = await real_handle(payload, runner)
                    fault = payload.get('context', {}).get('_json_boundary_fault')
                    if payload['action'] == 'prepare':
                        if fault in ('scope', 'request_id', 'conversation_id'):
                            result['binding'][fault] = 'foreign-' + fault
                        elif fault in ('input_revision', 'through_seq', 'control_version', 'business_control_version'):
                            result['binding'][fault] += 1
                        elif fault == 'missing_revision':
                            result['binding'].pop('input_revision')
                        elif fault == 'missing_scope':
                            result['binding'].pop('scope')
                        elif fault == 'string_revision':
                            result['binding']['input_revision'] = str(result['binding']['input_revision'])
                        elif fault == 'float_revision':
                            result['binding']['input_revision'] = float(result['binding']['input_revision'])
                        elif fault == 'sdk_version':
                            result['sdk_version'] = 'foreign-sdk-version'
                    if payload['action'] == 'reply_prepared':
                        if fault == 'reply_protocol':
                            result['reply_result_version'] = 'foreign-reply-protocol'
                        elif fault == 'missing_reply_protocol':
                            result.pop('reply_result_version')
                    return result

                reception.native_runner = fixed_runner
                reception.handle = controlled_handle
                raise SystemExit(reception.main())
                """, StandardCharsets.UTF_8);
        Path launcher = directory.resolve("synthetic-python");
        Files.writeString(launcher, "#!/bin/sh\nexec " + shellQuote(python.toString()) + " " + shellQuote(script.toString()) + " \"$@\"\n", StandardCharsets.UTF_8);
        Files.setPosixFilePermissions(launcher, PosixFilePermissions.fromString("rwx------"));
        return launcher;
    }

    private static void restoreProperty(String key, String previous) {
        if (previous == null) System.clearProperty(key); else System.setProperty(key, previous);
    }

    public static void main(String[] args) throws Exception {
        Path python = Path.of(System.getProperty("sales.sop.python", ".tools/sop-venv/bin/python")).toAbsolutePath();
        check(Files.isExecutable(python), "real installed Python SDK interpreter is available");
        Path temporary = Files.createTempDirectory("python-json-boundary-contract-");
        String oldPython = System.getProperty("sales.sop.python"), oldDiagnostics = System.getProperty("sales.reception.diagnostics");
        try {
            System.setProperty("sales.sop.python", driver(temporary, python).toString());
            System.setProperty("sales.reception.diagnostics", temporary.resolve("diagnostics").toString());
            PythonReception runtime = PythonReception.nativeRuntime();
            ObjectNode original = smallCommand("small-longs");
            check(original.path("binding").path("input_revision").isLong(), "regression starts with an in-memory LongNode revision");
            roundTrip(runtime, original);
            roundTrip(runtime, command("mixed-widths", 2, 1L, 1, 1L));
            roundTrip(runtime, command("beyond-int32", 2147483651L, 2147483652L, 2147483653L, 2147483653L));
            invalidReturnedBindings(runtime);
            invalidPreparedBindings(runtime);
            invalidProtocols(runtime);
            System.out.println("PythonReceptionJsonBoundaryContractCheck passed: " + assertions
                    + " assertions; real Python prepare/reply_prepared and native SOPEngine; mixed integer widths, int32 overflow, identity/type/prepared/hash/protocol fences; no model/business calls.");
        } finally {
            restoreProperty("sales.sop.python", oldPython);
            restoreProperty("sales.reception.diagnostics", oldDiagnostics);
            try (var files = Files.walk(temporary)) {
                for (Path file : files.sorted(Comparator.reverseOrder()).toList()) Files.deleteIfExists(file);
            }
        }
    }
}
