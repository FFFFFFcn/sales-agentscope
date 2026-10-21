package local.sales;

import com.fasterxml.jackson.databind.node.ObjectNode;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Set;

/** Validate actual synthetic Python archive envelopes at the Java runtime boundary. */
public final class PythonReceptionArchiveContractCheck {
    public static void main(String[] args) throws Exception {
        if (args.length != 1) throw new IllegalArgumentException("Expected native protocol fixture path");
        var rows = ConcernAnalysisContext.JSON.readTree(Files.readString(Path.of(args[0])));
        if (!rows.isArray() || rows.isEmpty()) throw new AssertionError("Expected command/result rows");
        Set<String> branches = Set.of("internet_hospital_referral", "consultation_unknown_diagnosis",
                "consultation_negative_feedback");
        int checked = 0;
        for (var row : rows) {
            ObjectNode command = (ObjectNode) row.path("command");
            ObjectNode expected = (ObjectNode) row.path("result");
            if (!branches.contains(command.path("sop_id").asText()))
                throw new AssertionError("Unexpected fixture SOP");
            ObjectNode actual = new PythonReception(ignored -> expected.deepCopy()).run(command);
            if (!actual.path("sop_state_usable").asBoolean()
                    || !actual.path("binding").equals(command.path("binding"))
                    || !actual.path("sop_run_id").equals(expected.path("sop_run_id"))
                    || !actual.path("projection").equals(expected.path("projection")))
                throw new AssertionError("Archive state rejected at row " + checked);
            if (command.path("action").asText().equals("reply_prepared")
                    && !actual.path("reply_text").equals(expected.path("reply_text")))
                throw new AssertionError("Archive reply changed at row " + checked);
            checked++;
        }
        System.out.println("PythonReceptionArchiveContractCheck passed: " + checked
                + " native prepare/reply envelopes across three consultation branches.");
    }
}
