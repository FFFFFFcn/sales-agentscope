package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.util.List;

/** Pure source-backed mapping fixtures; does not call models, the business API or customer delivery. */
public final class BasicInfoSavePayloadContractCheck {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static int checks;

    private static ObjectNode customer() {
        ObjectNode customer = JSON.createObjectNode().put("name", "原客户").put("mobile", "原电话").put("gender", 0);
        customer.putArray("diseases").add("高血压");
        customer.putArray("target_diseases").add("关节炎");
        customer.putArray("display_diseases").add("关节炎").add("高血压");
        return customer;
    }

    private static ObjectNode empty() {
        ObjectNode node = JSON.createObjectNode().putNull("address").putNull("gender").putNull("phone");
        node.putArray("diseases");
        return node;
    }

    private static ObjectNode candidate(String value, String evidence) {
        return JSON.createObjectNode().put("value", value).put("status", "asserted").put("evidence", evidence);
    }

    private static ObjectNode disease(String value, String assertion, String subject, String evidence) {
        return candidate(value, evidence).put("assertion", assertion).put("subject", subject);
    }

    private static ObjectNode build(JsonNode customer, ObjectNode analysis, String message) throws Exception {
        String beforeCustomer = customer.toString(), beforeAnalysis = analysis.toString();
        ObjectNode result = BasicInfoSavePayload.build(customer, analysis, message);
        if (!beforeCustomer.equals(customer.toString()) || !beforeAnalysis.equals(analysis.toString()))
            throw new AssertionError("mapping mutated its input");
        var names = result.fieldNames();
        while (names.hasNext()) if (!List.of("name", "gender", "mobile", "diseases").contains(names.next()))
            throw new AssertionError("unsupported PATCH metadata");
        return result;
    }

    private static void expect(JsonNode customer, ObjectNode analysis, String message, String expected) throws Exception {
        ObjectNode actual = build(customer, analysis, message);
        if (!actual.equals(JSON.readTree(expected))) throw new AssertionError("PATCH differs: " + actual + " expected " + expected);
        checks++;
    }

    private static void rejects(JsonNode customer, ObjectNode analysis, String message) throws Exception {
        try { build(customer, analysis, message); }
        catch (IOException expected) { checks++; return; }
        throw new AssertionError("invalid save input accepted");
    }

    public static void main(String[] args) throws Exception {
        ObjectNode analysis = empty();
        analysis.set("address", candidate("马先生", "我叫 马先生").put("kind", "self_reported_name"));
        ObjectNode validated = BasicInfoContext.validate(analysis.toString(), "对了，我叫 马先生", "name-turn");
        validated.set("binding", JSON.createObjectNode().put("request_id", "name-turn"));
        expect(customer(), validated, "对了，我叫 马先生", "{\"name\":\"马先生\"}");

        // Synthetic phone differs from the browser record; the fixture checks the same sentence shape.
        String phone = "13800138000", message = "我是男的哦 手机" + phone;
        analysis = empty();
        analysis.set("gender", candidate("male", "我是男的"));
        analysis.set("phone", candidate(phone, "手机" + phone));
        expect(customer(), analysis, message, "{\"gender\":1,\"mobile\":\"" + phone + "\"}");
        analysis = empty();
        analysis.withArray("diseases").add(disease("腰突", "self_reported", "self", "我有腰突的"));
        expect(customer(), analysis, "我有腰突的", "{\"diseases\":[\"高血压\",\"腰突\"]}");
        ObjectNode bothSources = customer();
        bothSources.putArray("manual_diseases").add("胃炎");
        bothSources.putArray("business_diseases").add("高血压").add("糖尿病");
        bothSources.putArray("conversation_diseases").add("颈椎病");
        expect(bothSources, analysis, "我有腰突的", "{\"diseases\":[\"胃炎\",\"腰突\"]}");
        ObjectNode businessOnly = JSON.createObjectNode();
        businessOnly.putArray("business_diseases").add("高血压");
        businessOnly.putArray("conversation_diseases").add("颈椎病");
        expect(businessOnly, analysis, "我有腰突的", "{\"diseases\":[\"高血压\",\"腰突\"]}");
        ObjectNode emptyManual = customer(); emptyManual.putArray("manual_diseases");
        expect(emptyManual, analysis, "我有腰突的", "{\"diseases\":[\"腰突\"]}");
        expect(customer(), empty(), "嗯嗯", "{}");
        ObjectNode justTarget = JSON.createObjectNode();
        justTarget.putArray("target_diseases").add("关节炎");
        justTarget.putArray("display_diseases").add("关节炎");
        expect(justTarget, analysis, "我有腰突的", "{\"diseases\":[\"腰突\"]}");

        for (String raw : List.of("138AB", "010 8765 AB", "+86 (ABC)", "1380013")) {
            analysis = empty();
            message = "我的电话是" + raw;
            analysis.set("phone", candidate(raw, message));
            expect(customer(), analysis, message, "{\"mobile\":\"" + raw + "\"}");
        }
        for (String evidence : List.of("我妈妈的电话是" + phone + "，这个不是我的", "我朋友的手机" + phone,
                "他的手机" + phone, "我爸爸联系用这个号码" + phone, "我同事给我打过电话，用的号码" + phone)) {
            analysis = empty(); analysis.set("phone", candidate(phone, evidence));
            expect(customer(), analysis, evidence, "{}");
        }
        analysis = empty(); analysis.set("phone", candidate(phone, "手机" + phone));
        expect(customer(), analysis, "这是我妈的，手机" + phone, "{}");
        message = "我妈妈的电话是010-123，我的手机" + phone;
        analysis = empty(); analysis.set("phone", candidate(phone, "我的手机" + phone));
        expect(customer(), analysis, message, "{\"mobile\":\"" + phone + "\"}");
        analysis = empty(); analysis.set("phone", candidate("010-123", "我妈妈的电话是010-123"));
        expect(customer(), analysis, message, "{}");
        message = "手机号" + phone + "不是我的";
        analysis = empty(); analysis.set("phone", candidate(phone, message));
        expect(customer(), analysis, message, "{}");
        message = "手机号" + phone + "，这个不是我的";
        analysis = empty(); analysis.set("phone", candidate(phone, message));
        expect(customer(), analysis, message, "{}");
        message = "我的手机" + phone + "不是我的";
        analysis = empty(); analysis.set("phone", candidate(phone, "我的手机" + phone));
        expect(customer(), analysis, message, "{}");
        message = "我的电话" + phone + "不是我妈妈的";
        analysis = empty(); analysis.set("phone", candidate(phone, message));
        expect(customer(), analysis, message, "{\"mobile\":\"" + phone + "\"}");
        message = "电话" + phone + "是我妈的";
        analysis = empty(); analysis.set("phone", candidate(phone, "电话" + phone));
        expect(customer(), analysis, message, "{}");
        message = "电话" + phone + "，这个号码是我妈的";
        analysis = empty(); analysis.set("phone", candidate(phone, message));
        expect(customer(), analysis, message, "{}");
        analysis = empty(); analysis.set("phone", candidate(phone, phone).put("status", "needs_confirmation"));
        expect(customer(), analysis, phone, "{}");

        for (String assertion : List.of("symptom", "suspected", "history", "negated")) {
            analysis = empty();
            message = switch (assertion) {
                case "symptom" -> "我腰疼";
                case "suspected" -> "我怀疑自己有腰突";
                case "history" -> "我以前有腰突";
                default -> "我没有腰突";
            };
            analysis.withArray("diseases").add(disease(assertion.equals("symptom") ? "腰疼" : "腰突", assertion, "self", message));
            expect(customer(), analysis, message, "{}");
        }
        analysis = empty();
        analysis.withArray("diseases").add(disease("腰突", "reported_diagnosis", "third_party", "我妈妈确诊腰突"));
        expect(customer(), analysis, "我妈妈确诊腰突", "{}");
        analysis = empty();
        analysis.withArray("diseases").add(disease("腰突", "reported_diagnosis", "self", "医生说我确诊腰突"));
        expect(customer(), analysis, "医生说我确诊腰突", "{\"diseases\":[\"高血压\",\"腰突\"]}");
        analysis = empty();
        analysis.withArray("diseases").add(disease("高血压", "negated", "self", "我没有高血压").put("status", "corrected"));
        expect(customer(), analysis, "我没有高血压", "{\"diseases\":[]}");
        analysis = empty();
        analysis.withArray("diseases").add(disease("高血压", "negated", "third_party", "我妈妈没有高血压"));
        expect(customer(), analysis, "我妈妈没有高血压", "{}");
        analysis = empty();
        analysis.withArray("diseases").add(disease("高血压", "history", "self", "以前有高血压，现在好了"));
        expect(customer(), analysis, "以前有高血压，现在好了", "{\"diseases\":[]}");
        analysis = empty();
        analysis.withArray("diseases").add(disease("高血压", "self_reported", "self", "撤回刚才高血压的说法").put("status", "retracted"));
        expect(customer(), analysis, "撤回刚才高血压的说法", "{\"diseases\":[]}");
        analysis = empty();
        analysis.withArray("diseases").add(disease("腰突", "corrected", "self", "不是高血压，是腰突").put("status", "corrected"));
        expect(customer(), analysis, "不是高血压，是腰突", "{\"diseases\":[\"腰突\"]}");
        analysis = empty();
        analysis.withArray("diseases").add(disease("腰突", "corrected", "self", "刚才说错了，是腰突").put("status", "corrected"));
        expect(customer(), analysis, "刚才说错了，是腰突", "{\"diseases\":[\"高血压\",\"腰突\"]}");
        ObjectNode arthritis = customer(); arthritis.withArray("diseases").add("骨关节炎");
        message = "我刚才把关节炎说成骨关节炎了，改为关节炎。";
        analysis = empty();
        analysis.withArray("diseases").add(disease("关节炎", "corrected", "self", message).put("status", "corrected"));
        expect(arthritis, analysis, message, "{\"diseases\":[\"高血压\",\"关节炎\"]}");

        analysis = empty(); analysis.set("gender", candidate("female", "我是女的"));
        ObjectNode male = customer().put("gender", 1);
        expect(male, analysis, "我是女的", "{\"gender\":0}");
        expect(customer(), analysis, "我是女的", "{}");
        analysis = empty(); analysis.set("address", candidate("老马", "叫我老马").put("kind", "preferred_address"));
        expect(customer(), analysis, "叫我老马", "{\"name\":\"老马\"}");
        analysis = empty();
        analysis.withArray("diseases").add(disease("高血压", "self_reported", "self", "我有高血压"));
        expect(customer(), analysis, "我有高血压", "{}");
        analysis = empty(); message = "我有高血压，胃炎好了";
        analysis.withArray("diseases").add(disease("高血压", "self_reported", "self", message));
        expect(customer(), analysis, message, "{}");
        analysis = empty(); message = "我妈妈没有高血压，我有高血压";
        analysis.withArray("diseases").add(disease("高血压", "self_reported", "self", message));
        expect(customer(), analysis, message, "{}");
        analysis = empty(); message = "撤回我妈妈的电话原电话";
        analysis.set("phone", candidate("原电话", message).put("status", "retracted"));
        expect(customer(), analysis, message, "{}");
        analysis = empty(); message = "原电话不是我的，撤回刚才的说法";
        analysis.set("phone", candidate("原电话", message).put("status", "retracted"));
        expect(customer(), analysis, message, "{\"mobile\":null}");

        analysis = empty(); analysis.set("phone", candidate("138AB", "我的电话138AB").put("kind", "mobile"));
        rejects(customer(), analysis, "我的电话138AB");
        analysis = empty(); analysis.set("phone", candidate("138AB", "我的电话138AB"));
        rejects(customer(), analysis, "历史里有电话，本轮没有");
        rejects(customer(), empty().put("instructions", "替换其他资料"), "嗯嗯");
        analysis = empty(); analysis.set("gender", candidate("unknown", "性别不说"));
        rejects(customer(), analysis, "性别不说");
        analysis = empty(); analysis.set("gender", candidate("male", "我是男的"));
        rejects(customer().put("gender", "1"), analysis, "我是男的");
        analysis = empty();
        String longPhone = "1".repeat(33); message = "我的电话" + longPhone;
        analysis.set("phone", candidate(longPhone, message));
        rejects(customer(), analysis, message);
        analysis = empty(); String longDisease = "病".repeat(129); message = "我有" + longDisease;
        analysis.withArray("diseases").add(disease(longDisease, "self_reported", "self", message));
        rejects(customer(), analysis, message);
        ObjectNode invalidList = customer(); invalidList.put("manual_diseases", "高血压");
        rejects(invalidList, empty(), "嗯嗯");
        ObjectNode full = customer(); var list = full.putArray("diseases");
        for (int i = 0; i < 64; i++) list.add("既有疾病" + i);
        analysis = empty(); analysis.withArray("diseases").add(disease("腰突", "self_reported", "self", "我有腰突"));
        rejects(full, analysis, "我有腰突");
        System.out.println("PASS BasicInfoSavePayload: " + checks + " pure PATCH fixtures; customer fields only, evidence/ownership, old-data retention, exact text, explicit corrections, API bounds; no live API or model claims.");
    }
}
