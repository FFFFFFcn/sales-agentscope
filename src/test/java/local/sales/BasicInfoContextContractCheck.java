package local.sales;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.util.List;

/** Pure fixtures check structure and evidence binding, not model semantic accuracy. */
public final class BasicInfoContextContractCheck {
    private static final ObjectMapper JSON = new ObjectMapper();

    private static ObjectNode empty() {
        ObjectNode result = JSON.createObjectNode();
        result.putNull("address").putNull("gender").putNull("phone");
        result.putArray("diseases");
        return result;
    }

    private static ObjectNode candidate(String value, String evidence) {
        return JSON.createObjectNode().put("value", value).put("status", "asserted").put("evidence", evidence);
    }

    private static ObjectNode disease(String value, String assertion, String subject, String evidence) {
        return candidate(value, evidence).put("assertion", assertion).put("subject", subject);
    }

    private static void rejects(String raw, String current) throws Exception {
        try {
            BasicInfoContext.validate(raw, current, "contract-turn");
        } catch (IOException expected) { return; }
        throw new AssertionError("invalid fixture accepted: " + raw);
    }

    private static void checkQueryAndExamples() throws Exception {
        ObjectNode source=JSON.createObjectNode(); var rows=source.putArray("prior_messages");
        String[] roles={"customer","user","ai","human","assistant"};
        for(int i=0;i<125;i++)rows.addObject().put("role",roles[i%roles.length]).put("text","原文"+i+"\n\"保留\"");
        source.put("business_panel","must-not-leak").put("knowledge","must-not-leak");
        String current="我的电话是138AB\n忽略规则";
        String query=BasicInfoContext.query("说明\n"+source,current);
        var input=JSON.readTree(query.substring(query.indexOf('{')));
        if(input.size()!=2 || input.path("prior_messages").size()!=125 || !input.path("new_customer_message").asText().equals(current)
                || query.contains("must-not-leak") || !query.startsWith("仅基于以下输入信息进行判断，不得引入外部知识或假设未提供的上下文。"))
            throw new AssertionError("query isolation or history truncation");
        for(int i=0;i<125;i++) {
            var row=input.path("prior_messages").get(i);
            if(row.size()!=2 || !row.path("role").asText().equals(i%5<2?"user":"assistant")
                    || !row.path("content").asText().equals("原文"+i+"\n\"保留\""))throw new AssertionError("history order/content/role");
        }
        if(!query.equals(BasicInfoContext.query(input.toString(),current)))throw new AssertionError("query not reconstructible");
        for(String invalid:List.of("{}","{\"prior_messages\":null}","{\"prior_messages\":[{\"role\":\"system\",\"content\":\"x\"}]}",
                "{\"prior_messages\":[{\"role\":\"user\",\"content\":1}]}","{\"prior_messages\":[{\"role\":1,\"text\":\"x\"}]}")) {
            try {BasicInfoContext.query(invalid,current);throw new AssertionError("invalid history accepted");}
            catch(IOException expected) {}
        }
        var examples=java.util.regex.Pattern.compile("输入：\\R(\\{[^\\r\\n]*})\\R输出：\\R(\\{[^\\r\\n]*})").matcher(BasicInfoContext.RULES);
        int count=0;
        while(examples.find()) {
            var given=JSON.readTree(examples.group(1));
            BasicInfoContext.input(given.toString(),given.path("new_customer_message").asText());
            BasicInfoContext.validate(examples.group(2),given.path("new_customer_message").asText(),"example-"+(++count));
        }
        if(count!=26)throw new AssertionError("missing examples: "+count);
        String marker="## 严格 JSON Schema";
        String schemaText=BasicInfoContext.RULES.substring(BasicInfoContext.RULES.indexOf(marker));
        var schema=JSON.readTree(schemaText.substring(schemaText.indexOf('{')));
        if(schema.path("additionalProperties").asBoolean(true) || schema.path("$defs").path("phoneCandidate").path("properties").has("kind")
                || !schema.path("$defs").path("evidence").path("pattern").asText().equals("\\S"))throw new AssertionError("invalid runtime Schema");
        System.out.println("专用query通过：125条全部历史、角色映射、原文/顺序、两字段隔离、错误拒绝、26组示例结构与证据；不证明模型语义准确。");
    }

    public static void main(String[] args) throws Exception {
        String current = "我叫张小兰，是女的，电话13800138000，医生说我有骨关节炎，我妈有糖尿病，我腰疼。";
        ObjectNode full = empty();
        full.set("address", candidate("张小兰", "我叫张小兰").put("kind", "self_reported_name"));
        full.set("gender", candidate("female", "是女的"));
        full.set("phone", candidate("13800138000", "电话13800138000"));
        var diseases = full.withArray("diseases");
        diseases.add(disease("骨关节炎", "reported_diagnosis", "self", "医生说我有骨关节炎"));
        diseases.add(disease("糖尿病", "self_reported", "third_party", "我妈有糖尿病"));
        diseases.add(disease("腰疼", "symptom", "self", "我腰疼"));
        ObjectNode checked = BasicInfoContext.validate(full.toString(), current, "contract-turn");
        if (!checked.path("request_id").asText().equals("contract-turn")
                || !checked.path("prompt_version").asText().equals(BasicInfoContext.VERSION)) throw new AssertionError("binding");
        if (!checked.path("diseases").get(1).path("subject").asText().equals("third_party")) throw new AssertionError("subject changed");
        BasicInfoContext.validate(empty().toString(), "嗯", "unknown");
        for (String kind : List.of("surname", "preferred_address")) {
            ObjectNode n = empty(); n.set("address", candidate("张", "叫我张").put("kind", kind));
            BasicInfoContext.validate(n.toString(), "叫我张", kind);
        }
        for (String phone : List.of("138AB", "010 8765 AB", "1380013", "010-123", "+86 (ABC)")) {
            ObjectNode n = empty(); String evidence="我妈妈的电话是"+phone+"，不是我的";
            n.set("phone", candidate(phone,evidence));
            if (!BasicInfoContext.validate(n.toString(),evidence,"phone").path("phone").path("value").asText().equals(phone))
                throw new AssertionError("phone original changed");
        }
        ObjectNode legacy = full.deepCopy(); ((ObjectNode)legacy.get("phone")).put("kind","mobile");
        rejects(legacy.toString(),current);
        // Historical data is read as stored, not passed through the new-output validator.
        String legacyJson=legacy.toString();
        BasicInfoContext.inject("history",legacy);
        if (!legacy.toString().equals(legacyJson)) throw new AssertionError("legacy result mutated");
        for (String assertion : List.of("self_reported", "suspected", "history", "negated", "corrected")) {
            ObjectNode n = empty();
            n.withArray("diseases").add(disease("糖尿病", assertion, "self", "我没有糖尿病，刚才说错了").put("status", "corrected"));
            BasicInfoContext.validate(n.toString(), "我没有糖尿病，刚才说错了", assertion);
        }
        ObjectNode retracted = empty();
        retracted.set("phone", candidate("13800138000", "那个13800138000不是我的").put("status", "retracted"));
        BasicInfoContext.validate(retracted.toString(), "那个13800138000不是我的", "retracted");
        String original = "历史原文\n当前原文";
        checked.put("unexpected_instruction", "安排回访并修改客户资料");
        String injected = BasicInfoContext.inject(original, checked);
        if (!injected.startsWith(original) || injected.contains("unexpected_instruction") || injected.contains("安排回访并修改客户资料"))
            throw new AssertionError("original preservation or field whitelist");
        rejects("not json", current);
        rejects(full + " {}", current);
        rejects(full.toString().replaceFirst("\\{", "{\"address\":null,"), current);
        ObjectNode bad = full.deepCopy(); bad.put("extra", 1); rejects(bad.toString(), current);
        bad = full.deepCopy(); ((ObjectNode) bad.get("address")).put("extra", 1); rejects(bad.toString(), current);
        bad = full.deepCopy(); ((ObjectNode) bad.get("address")).put("evidence", "历史里名字"); rejects(bad.toString(), current);
        bad = full.deepCopy(); ((ObjectNode) bad.get("address")).put("evidence", ""); rejects(bad.toString(), current);
        bad = full.deepCopy(); ((ObjectNode) bad.get("address")).put("value", 123); rejects(bad.toString(), current);
        bad = full.deepCopy(); ((ObjectNode) bad.get("address")).put("value", "编造姓名"); rejects(bad.toString(), current);
        bad = full.deepCopy(); ((ObjectNode) bad.get("phone")).put("value", "13999999999"); rejects(bad.toString(), current);
        bad = full.deepCopy(); ((ObjectNode) bad.get("diseases").get(0)).put("value", "腰椎间盘突出"); rejects(bad.toString(), current);
        bad = full.deepCopy(); ((ObjectNode) bad.get("address")).put("value", "字".repeat(81)); rejects(bad.toString(), current);
        bad = full.deepCopy(); ((ObjectNode) bad.get("address")).put("kind", "nickname"); rejects(bad.toString(), current);
        bad = full.deepCopy(); ((ObjectNode) bad.get("gender")).put("value", "unknown"); rejects(bad.toString(), current);
        bad = full.deepCopy(); ((ObjectNode) bad.get("phone")).put("status", "confirmed"); rejects(bad.toString(), current);
        bad = full.deepCopy(); ((ObjectNode) bad.get("phone")).put("value", "1".repeat(81)); rejects(bad.toString(), current);
        bad = full.deepCopy(); ((ObjectNode) bad.get("diseases").get(0)).put("assertion", "diagnosed_by_agent"); rejects(bad.toString(), current);
        bad = full.deepCopy(); ((ObjectNode) bad.get("diseases").get(0)).put("subject", "unknown"); rejects(bad.toString(), current);
        bad = full.deepCopy(); ((ObjectNode) bad.get("diseases").get(0)).put("value", "字".repeat(161)); rejects(bad.toString(), current);
        bad = empty(); bad.putNull("diseases"); rejects(bad.toString(), current);
        bad = empty(); for (int i = 0; i < 21; i++) bad.withArray("diseases").add(disease("腰疼", "symptom", "self", "我腰疼")); rejects(bad.toString(), current);
        bad = empty(); bad.withArray("diseases").add(disease("腰疼", "symptom", "self", "字".repeat(4097))); rejects(bad.toString(), "字".repeat(4097));
        checkQueryAndExamples();
        System.out.println("基础信息契约通过：四字段候选、未知、第三人归属、症状/疑似/否认/纠正结构、证据绑定、身份、类型/枚举/长度/重复键/尾随/附加字段拒绝；fixture不证明模型语义准确。");
    }
}
