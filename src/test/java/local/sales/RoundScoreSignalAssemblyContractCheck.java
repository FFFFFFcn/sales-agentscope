package local.sales;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;

/** Offline model-contract regression; no external model, saved customers, or business HTTP requests. */
public final class RoundScoreSignalAssemblyContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static int checks;
    private static void check(boolean condition,String name){checks++;if(!condition)throw new AssertionError(name);}
    private static ObjectNode input(String text){
        ObjectNode input=JSON.createObjectNode();
        ObjectNode current=input.putObject("current_message").put("message_key","new-synthetic-message").put("role","customer").put("text",text);
        input.putArray("messages").add(current.deepCopy());
        input.putObject("previous_ledger").putArray("facts");
        return input;
    }
    private static ObjectNode empty(){ObjectNode raw=JSON.createObjectNode();raw.putArray("behaviors");raw.putArray("state_signals");return raw;}
    private static ObjectNode behavior(String name,String quote){
        ObjectNode raw=empty();ObjectNode behavior=raw.withArray("behaviors").addObject();
        behavior.put("name",name).put("fact","合成客户的本轮事实").put("fact_key","当前目标商品的独立合成事实").put("relationship","新事实").putNull("related_fact_ref");
        behavior.putArray("evidence").addObject().put("message_key","new-synthetic-message").put("quote",quote);
        return raw;
    }
    private static void rejects(ObjectNode raw,ObjectNode input,String code)throws Exception{
        try{RoundScoreContext.validate(raw.toString(),input);}catch(IOException expected){check(expected.getMessage().equals("invalid_round_score_"+code),code+" actual "+expected.getMessage());return;}
        throw new AssertionError("invalid fixture accepted "+code);
    }
    public static void main(String[] args)throws Exception{
        ObjectNode in=input("我想知道多少钱，今天先不买。请不要再给我推销。");
        for(String name:new String[]{"暂缓或取消购买","信任拒绝","拒绝营销","使用不适"}){
            ObjectNode raw=behavior(name,"请不要再给我推销");
            ObjectNode output=RoundScoreContext.validate(raw.toString(),in);
            JsonNode signal=output.path("downgrade_signals").get(0);
            check(signal.path("name").asText().equals(name),"downgrade name from single behavior "+name);
            check(signal.path("evidence").equals(raw.path("behaviors").get(0).path("evidence")),"exact copied evidence "+name);
            check(!output.has("state_signals")&&output.size()==3,"canonical output shape "+name);
        }
        for(String name:new String[]{"咨询商品知识","认可商品价值","成交前正向体验","成交后正向体验","主动问价","明确购买","推进购买细节"}){
            ObjectNode raw=behavior(name,"我想知道多少钱");
            ObjectNode output=RoundScoreContext.validate(raw.toString(),in);
            JsonNode signal=output.path("upgrade_signals").get(0);
            check(signal.path("name").asText().equals(name),"upgrade name from behavior "+name);
            check(signal.path("evidence").equals(raw.path("behaviors").get(0).path("evidence")),"upgrade exact copied evidence "+name);
        }
        for(String relation:new String[]{"重复事实","纠正事实"}){
            ObjectNode raw=behavior("主动问价","我想知道多少钱");
            ((ObjectNode)raw.path("behaviors").get(0)).put("relationship",relation).put("related_fact_ref","prior-fact");
            ObjectNode prior=in.deepCopy();prior.withObject("previous_ledger").withArray("facts").addObject().put("id","prior-fact").put("fact_key","当前目标商品的独立合成事实").put("active",true);
            check(RoundScoreContext.validate(raw.toString(),prior).path("upgrade_signals").isEmpty(),"no upgrade for "+relation);
        }
        ObjectNode state=empty();state.withArray("state_signals").addObject().put("name","愿意了解").putArray("evidence").addObject().put("message_key","new-synthetic-message").put("quote","我想知道多少钱");
        ObjectNode output=RoundScoreContext.validate(state.toString(),in);
        check(output.path("upgrade_signals").get(0).path("level").asText().equals("LV2"),"willing remains separate state");
        for(String name:new String[]{"拒绝产品","不再了解","撤销价值认可","恢复营销","不适解除"}){
            ObjectNode raw=state.deepCopy();((ObjectNode)raw.path("state_signals").get(0)).put("name",name);
            check(RoundScoreContext.validate(raw.toString(),in).path("downgrade_signals").get(0).path("name").asText().equals(name),"non-behavior state "+name);
        }
        ObjectNode invalid=state.deepCopy();((ObjectNode)invalid.path("state_signals").get(0)).put("name","拒绝营销");rejects(invalid,in,"enum");
        invalid=state.deepCopy();invalid.withArray("state_signals").add(invalid.path("state_signals").get(0).deepCopy());rejects(invalid,in,"duplicate_state_signal");
        invalid=behavior("拒绝营销","并不存在的证据");rejects(invalid,in,"evidence_source");
        invalid=empty();invalid.putArray("downgrade_signals");rejects(invalid,in,"fields");
        ObjectNode paused=RoundScoreContext.validate(empty().toString(),input("今天不聊了，请停止交流。"));
        check(paused.path("behaviors").isEmpty()&&paused.path("downgrade_signals").isEmpty(),"pause fixture produces no invented deduction or limit");
        check(RoundScoreContext.RULES.contains("不等于暂缓或取消购买、拒绝营销或不再了解"),"prompt distinguishes pause from purchase withdrawal");
        // Canonical historical contract remains strict: do not silently repair old inconsistent signals.
        invalid=behavior("暂缓或取消购买","今天先不买");invalid.remove("state_signals");invalid.putArray("upgrade_signals");
        invalid.putArray("downgrade_signals").addObject().put("name","拒绝营销").putArray("evidence").addObject().put("message_key","new-synthetic-message").put("quote","请不要再给我推销");
        rejects(invalid,in,"unsupported_downgrade");
        System.out.println("RoundScoreSignalAssemblyContractCheck: "+checks+" checks passed; synthetic contract only, no real-model semantic evidence.");
    }
}
