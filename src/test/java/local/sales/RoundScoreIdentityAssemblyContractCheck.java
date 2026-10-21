package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;

/** Offline identity regression matching the shape of the new-session failure; never replays that request. */
public final class RoundScoreIdentityAssemblyContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static int checks;
    private static final String KEY="恒古骨伤愈合剂单瓶价格咨询";
    private static void check(boolean ok,String name){checks++;if(!ok)throw new AssertionError(name);}
    private static ObjectNode input(){
        ObjectNode input=JSON.createObjectNode();
        ObjectNode current=input.putObject("current_message").put("message_key","new-synthetic-identity-message").put("role","customer").put("text","如果我决定购买，从哪个入口进入？");
        input.putArray("messages").add(current.deepCopy());
        input.putObject("previous_ledger").putArray("facts").addObject().put("id","synthetic-prior-price:0").put("fact_key",KEY).put("active",true);
        return input;
    }
    private static ObjectNode raw(String relation){
        ObjectNode raw=JSON.createObjectNode();ObjectNode b=raw.putArray("behaviors").addObject();
        b.put("name","推进购买细节").put("fact","客户询问决定购买后的下单入口").put("relationship",relation).put("related_fact_ref","synthetic-prior-price:0");
        b.putArray("evidence").addObject().put("message_key","new-synthetic-identity-message").put("quote","如果我决定购买，从哪个入口进入？");
        raw.putArray("state_signals");return raw;
    }
    private static ObjectNode b(ObjectNode raw){return (ObjectNode)raw.path("behaviors").get(0);}
    private static void rejects(ObjectNode raw,ObjectNode input,String code)throws Exception{
        try{RoundScoreContext.validate(raw.toString(),input);}catch(IOException expected){check(expected.getMessage().equals("invalid_round_score_"+code),code+" actual "+expected.getMessage());return;}
        throw new AssertionError("invalid identity fixture accepted: "+code);
    }
    public static void main(String[] args)throws Exception{
        for(String relation:new String[]{"重复事实","升级事实","纠正事实"})for(String identity:new String[]{"omitted","null","different-model-key"}){
            ObjectNode raw=raw(relation),input=input();
            if(identity.equals("null"))b(raw).putNull("fact_key");
            if(identity.equals("different-model-key"))b(raw).put("fact_key","恒古骨伤愈合剂本次购买决定");
            ObjectNode original=raw.deepCopy(),prior=input.deepCopy();
            ObjectNode assembled=RoundScoreContext.validate(raw.toString(),input);
            JsonNode behavior=assembled.path("behaviors").get(0);
            check(behavior.path("fact_key").asText().equals(KEY),relation+" authoritative key for "+identity);
            for(String field:new String[]{"name","fact","relationship","related_fact_ref","evidence"})check(behavior.path(field).equals(b(original).path(field)),"customer semantic field remains exact "+field);
            check(raw.equals(original)&&input.equals(prior),"raw model and input untouched "+identity);
        }
        ObjectNode invalid=raw("升级事实");b(invalid).put("related_fact_ref","invented-id");rejects(invalid,input(),"fact_ref");
        ObjectNode inactive=input();((ObjectNode)inactive.path("previous_ledger").path("facts").get(0)).put("active",false);rejects(raw("升级事实"),inactive,"fact_ref");
        ObjectNode corrected=input();((ObjectNode)corrected.path("previous_ledger").path("facts").get(0)).put("status","corrected");rejects(raw("纠正事实"),corrected,"fact_ref");
        ObjectNode duplicate=input();duplicate.withObject("previous_ledger").withArray("facts").add(duplicate.path("previous_ledger").path("facts").get(0).deepCopy());rejects(raw("升级事实"),duplicate,"ledger_duplicate_id");
        invalid=raw("升级事实");invalid.withArray("behaviors").add(b(invalid).deepCopy());rejects(invalid,input(),"duplicate_fact_key");
        invalid=raw("新事实");b(invalid).put("fact_key",KEY).putNull("related_fact_ref");rejects(invalid,input(),"known_fact_as_new");
        invalid=raw("新事实");b(invalid).put("fact_key","恒古骨伤愈合剂独立配送安排");rejects(invalid,input(),"new_fact_ref");
        ObjectNode fresh=raw("新事实");b(fresh).put("fact_key","恒古骨伤愈合剂独立配送安排").putNull("related_fact_ref");
        check(RoundScoreContext.validate(fresh.toString(),input()).path("behaviors").get(0).path("fact_key").asText().equals("恒古骨伤愈合剂独立配送安排"),"new semantic identity is not overridden");
        invalid=raw("升级事实");((ObjectNode)b(invalid).path("evidence").get(0)).put("quote","我已经决定购买");rejects(invalid,input(),"evidence_source");
        invalid=raw("升级事实");b(invalid).put("extra_identity","unexpected");rejects(invalid,input(),"fields");
        // Historical canonical format remains strict; no identity normalization is applied to its fact_key.
        ObjectNode canonical=RoundScoreContext.validate(raw("升级事实").toString(),input());b(canonical).put("fact_key","恒古骨伤愈合剂本次购买决定");rejects(canonical,input(),"fact_key_changed");
        check(RoundScoreContext.VERSION.equals("round-score-prompt-v4")&&RoundScoreContext.WORKFLOW_VERSION.equals("round-score-pipeline-v4"),"new prompt and pipeline version");
        System.out.println("RoundScoreIdentityAssemblyContractCheck: "+checks+" checks passed; original failed business request was read only and never rerun.");
    }
}
