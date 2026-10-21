package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.util.LinkedHashSet;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Converts this turn's grounded candidates to the existing narrow customer PATCH. */
final class BasicInfoSavePayload {
    private static final ObjectMapper JSON = new ObjectMapper();
    private static final Set<String> FIELDS = Set.of("address", "gender", "phone", "diseases");
    private static final Set<String> METADATA = Set.of("request_id", "prompt_version", "binding");
    private static final Pattern PHONE_LABEL = Pattern.compile("手机|电话|号码|联系方式|联系我|打给我|给我打");
    private static final Pattern PHONE_SELF = Pattern.compile(
            "(?:我本人|我自己|本人|我)(?:的)?(?:手机|电话|号码|联系方式)|我的|本人的|我自己的");
    private static final Pattern PHONE_OTHER = Pattern.compile(
            "(?:我(?:的)?|他(?:的)?|她(?:的)?)?(?:妈妈|母亲|爸爸|父亲|老公|老婆|丈夫|妻子|孩子|儿子|女儿|朋友|同事|哥哥|姐姐|弟弟|妹妹|家人|奶奶|爷爷|外婆|外公|客户|联系人|妈|爸|哥|姐|弟|妹)"
                    + "|别人|其他人|对方|[他她](?:们)?|[\\p{IsHan}]{1,4}(?:先生|女士|阿姨|叔叔|老师)的(?:手机|电话|号码)");
    private static final Pattern PHONE_AFTER_OTHER = Pattern.compile(
            "^(?:[，,\\s]*(?:这个|这|该|那个|那)(?:号码|手机|电话)?(?:是|属于|为|归)|\\s*(?:是|属于|为|归))(?:"
                    + PHONE_OTHER.pattern() + ")");
    private static final Pattern NOT_OWN_PHONE = Pattern.compile(
            "(?:不是|并非|不属于)(?:我本人(?:的)?|我自己(?:的)?|本人(?:的)?|我的|我(?:在)?用的)"
                    + "|(?:不是|并非|不属于)我(?=[，,。！!？?;；\\s]|$)|别记(?:成)?我的");
    private static final Pattern PHONE_AFTER_DISCLAIMER = Pattern.compile(
            "^[，,\\s]*(?:这个(?:号码|电话|手机)?|这|该号码|该电话|那个(?:号码|电话|手机)?|号码)?(?:并)?(?:不是我的|不属于我|并非我的)");
    private static final Pattern RETRACTION = Pattern.compile("撤回|作废|说错|写错|记错|填错|弄错|不对|不是|没有|并非");

    private BasicInfoSavePayload() {}

    static ObjectNode build(JsonNode currentCustomer, JsonNode validatedAnalysis, String currentMessage) throws IOException {
        if (currentCustomer == null || !currentCustomer.isObject() || validatedAnalysis == null
                || !validatedAnalysis.isObject() || currentMessage == null)
            throw new IOException("invalid_basic_info_save_input");
        ObjectNode candidates = JSON.createObjectNode();
        for (String field : FIELDS) {
            if (!validatedAnalysis.has(field)) throw new IOException("invalid_basic_info_save_fields");
            candidates.set(field, validatedAnalysis.get(field));
        }
        var names = validatedAnalysis.fieldNames();
        while (names.hasNext()) {
            String field = names.next();
            if (!FIELDS.contains(field) && !METADATA.contains(field)) throw new IOException("invalid_basic_info_save_fields");
        }
        // Recheck the exact four-field contract and current-message evidence at the write boundary.
        JsonNode analysis = BasicInfoContext.validate(candidates.toString(), currentMessage, "customer-patch");
        validateScalar(currentCustomer, "name", false);
        validateScalar(currentCustomer, "mobile", false);
        validateScalar(currentCustomer, "gender", true);
        LinkedHashSet<String> originalDiseases = customerDiseases(currentCustomer);
        LinkedHashSet<String> nextDiseases = new LinkedHashSet<>(originalDiseases);
        ObjectNode patch = JSON.createObjectNode();

        JsonNode address = analysis.path("address");
        if (actionable(address)) putTextChange(patch, currentCustomer, "name", address.path("value").asText(), 128);
        else if (retracted(address) && sameText(currentCustomer, "name", address.path("value").asText())
                && RETRACTION.matcher(address.path("evidence").asText()).find()) patch.putNull("name");

        JsonNode gender = analysis.path("gender");
        if (actionable(gender)) {
            int value = gender.path("value").asText().equals("male") ? 1 : 0;
            if (!currentCustomer.path("gender").isIntegralNumber() || currentCustomer.path("gender").asInt() != value)
                patch.put("gender", value);
        }

        JsonNode phone = analysis.path("phone");
        if (actionable(phone) && ownPhone(phone, currentMessage))
            putTextChange(patch, currentCustomer, "mobile", phone.path("value").asText(), 32);
        else if (retracted(phone) && sameText(currentCustomer, "mobile", phone.path("value").asText())
                && RETRACTION.matcher(phone.path("evidence").asText()).find()
                && (NOT_OWN_PHONE.matcher(phone.path("evidence").asText()).find() || ownPhone(phone, currentMessage)))
            patch.putNull("mobile");

        for (JsonNode disease : analysis.path("diseases")) {
            if (!disease.path("subject").asText().equals("self")
                    || disease.path("status").asText().equals("needs_confirmation")) continue;
            String value = disease.path("value").asText();
            String assertion = disease.path("assertion").asText(), evidence = disease.path("evidence").asText();
            if (retracted(disease)) {
                if (RETRACTION.matcher(evidence).find()) nextDiseases.remove(value);
                continue;
            }
            if (assertion.equals("negated")) {
                if (disclaims(evidence, value)) nextDiseases.remove(value);
                continue;
            }
            if (assertion.equals("history")) {
                // Past disease alone does not prove recovery; remove only an explicitly resolved same-name item.
                if (resolvedHistory(evidence, value)) nextDiseases.remove(value);
                continue;
            }
            if (!actionable(disease) || !Set.of("self_reported", "reported_diagnosis", "corrected").contains(assertion)) continue;
            if (disclaims(evidence, value) || resolvedHistory(evidence, value)) {
                nextDiseases.remove(value);
                continue;
            }
            if (disease.path("status").asText().equals("corrected") || assertion.equals("corrected"))
                for (String old : originalDiseases)
                    if (!old.equals(value) && explicitlyReplaces(evidence, old, value)) nextDiseases.remove(old);
            requireLength(value, 128, "disease");
            nextDiseases.add(value);
        }
        if (!nextDiseases.equals(originalDiseases)) {
            if (nextDiseases.size() > 64) throw new IOException("basic_info_save_too_many_diseases");
            var list = patch.putArray("diseases");
            nextDiseases.forEach(list::add);
        }
        return patch;
    }

    private static boolean actionable(JsonNode candidate) {
        return candidate.isObject() && Set.of("asserted", "corrected").contains(candidate.path("status").asText());
    }

    private static boolean retracted(JsonNode candidate) {
        return candidate.isObject() && candidate.path("status").asText().equals("retracted");
    }

    private static void validateScalar(JsonNode customer, String field, boolean gender) throws IOException {
        JsonNode value = customer.get(field);
        if (value == null || value.isNull()) return;
        if (gender ? !value.isIntegralNumber() || !value.canConvertToInt() || value.asInt() < 0 || value.asInt() > 1 : !value.isTextual())
            throw new IOException("invalid_basic_info_customer_" + field);
    }

    private static LinkedHashSet<String> customerDiseases(JsonNode customer) throws IOException {
        LinkedHashSet<String> result = new LinkedHashSet<>();
        // PATCH replaces the writable manual set. Do not migrate other source domains into it.
        String field = customer.hasNonNull("manual_diseases") ? "manual_diseases"
                : customer.hasNonNull("diseases") ? "diseases" : "business_diseases";
        JsonNode list = customer.get(field);
        if (list == null || list.isNull()) return result;
        if (!list.isArray()) throw new IOException("invalid_basic_info_customer_diseases");
        for (JsonNode disease : list) {
            if (!disease.isTextual()) throw new IOException("invalid_basic_info_customer_diseases");
            requireLength(disease.asText(), 128, "disease");
            result.add(disease.asText());
        }
        if (result.size() > 64) throw new IOException("basic_info_save_too_many_diseases");
        return result;
    }

    private static void putTextChange(ObjectNode patch, JsonNode customer, String field, String value, int max) throws IOException {
        requireLength(value, max, field);
        if (!sameText(customer, field, value)) patch.put(field, value);
    }

    private static boolean sameText(JsonNode customer, String field, String value) {
        return customer.path(field).isTextual() && customer.path(field).asText().equals(value);
    }

    private static void requireLength(String value, int max, String field) throws IOException {
        if (value.isBlank() || value.codePointCount(0, value.length()) > max)
            throw new IOException("invalid_basic_info_save_" + field + "_length");
    }

    private static boolean ownPhone(JsonNode phone, String message) {
        String evidence = phone.path("evidence").asText(), value = phone.path("value").asText();
        int valueAt = evidence.lastIndexOf(value);
        String local = clause(evidence, valueAt, value.length());
        int absolute = message.indexOf(evidence) + valueAt;
        String surrounding = clause(message, absolute, value.length());
        if (NOT_OWN_PHONE.matcher(local).find()
                || PHONE_AFTER_DISCLAIMER.matcher(evidence.substring(valueAt + value.length())).find()
                || NOT_OWN_PHONE.matcher(surrounding).find()
                || PHONE_AFTER_DISCLAIMER.matcher(message.substring(absolute + value.length())).find()
                || PHONE_AFTER_OTHER.matcher(evidence.substring(valueAt + value.length())).find()
                || PHONE_AFTER_OTHER.matcher(message.substring(absolute + value.length())).find()) return false;
        int localOwner = owner(local.substring(0, local.lastIndexOf(value)));
        if (localOwner != 0) return localOwner > 0;
        int evidenceOwner = owner(evidence.substring(0, valueAt));
        if (evidenceOwner != 0) return evidenceOwner > 0;
        int messageOwner = owner(message.substring(0, absolute));
        if (messageOwner != 0) return messageOwner > 0;
        // A bare reply number, or this customer's unqualified phone label, supplies their own contact.
        return PHONE_LABEL.matcher(local).find() || PHONE_LABEL.matcher(surrounding).find() || message.strip().equals(value);
    }

    private static String clause(String text, int at, int length) {
        int start = at, end = at + length;
        while (start > 0 && !boundary(text.charAt(start - 1))) start--;
        while (end < text.length() && !boundary(text.charAt(end))) end++;
        return text.substring(start, end);
    }

    private static boolean boundary(char value) { return "，,。.!！?？;；\n\r".indexOf(value) >= 0; }

    private static int owner(String before) {
        int self = lastMatch(PHONE_SELF, before), other = lastMatch(PHONE_OTHER, before);
        if (self < 0 && other < 0) return 0;
        return self > other ? 1 : -1;
    }

    private static int lastMatch(Pattern pattern, String text) {
        int at = -1;
        Matcher matcher = pattern.matcher(text);
        while (matcher.find()) at = matcher.start();
        return at;
    }

    private static boolean disclaims(String evidence, String value) {
        String q = Pattern.quote(value);
        int lastValue = evidence.lastIndexOf(value);
        Matcher before = Pattern.compile("(?:没有|没患|未患|不患|没得|并非|不是|排除)(?:患有|患|得了|得|有|是|的|\\s)*" + q).matcher(evidence);
        while (before.find()) if (before.end() == lastValue + value.length()) return true;
        Matcher after = Pattern.compile(q + "(?:并)?(?:不是|不属于)(?:我|本人)").matcher(evidence);
        while (after.find()) if (after.start() == lastValue) return true;
        return false;
    }

    private static boolean resolvedHistory(String evidence, String value) {
        return Pattern.compile(Pattern.quote(value)
                + "[，,\\s]*(?:(?:现在|已经|早就|早已|目前|后来|但|不过|都|也|完全|已)[，,\\s]*)*(?:好了|痊愈|治愈|没有了|没了)")
                .matcher(evidence).find();
    }

    private static boolean explicitlyReplaces(String evidence, String old, String replacement) {
        String previous = Pattern.quote(old), next = Pattern.quote(replacement);
        String gap = "[，,、\\s]*";
        return disclaims(evidence, old)
                || Pattern.compile(previous + "(?:说错了|写错了|记错了|记录错了|填错了)?" + gap
                        + "(?:改成|改为|更正为|更正成|换成|纠正为|纠正成|其实是)" + gap + next).matcher(evidence).find()
                || Pattern.compile("把" + next + "说成" + previous).matcher(evidence).find();
    }
}
