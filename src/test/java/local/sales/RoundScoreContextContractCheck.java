package local.sales;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;

/** Offline structural checks; fixtures are not evidence of real-model semantic accuracy. */
public final class RoundScoreContextContractCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static int accepted,rejected;
    private static ObjectNode input() {
        ObjectNode n=JSON.createObjectNode();
        n.putObject("current_message").put("message_key","m1").put("role","customer").put("text","多少钱？我要两盒，刚才说错了，现在先不买。");
        n.putArray("messages").add(n.path("current_message").deepCopy());
        n.putObject("previous_ledger").putArray("facts").addObject().put("id","f1").put("fact_key","当前目标商品的本次购买决定").put("active",true);
        return n;
    }
    private static ObjectNode fixture(String relation) {
        ObjectNode n=JSON.createObjectNode();
        ObjectNode b=n.putArray("behaviors").addObject();b.put("name","主动问价").put("fact","咨询商品价格").put("fact_key","当前目标商品的本次购买决定").put("relationship",relation);
        if(relation.equals("新事实"))b.putNull("related_fact_ref");else b.put("related_fact_ref","f1");
        b.putArray("evidence").addObject().put("message_key","m1").put("quote","多少钱");
        n.putArray("upgrade_signals");n.putArray("downgrade_signals");return n;
    }
    private static void accepts(ObjectNode n,ObjectNode input)throws Exception {RoundScoreContext.validate(n.toString(),input);accepted++;}
    private static void rejects(String raw,ObjectNode input)throws Exception {
        try {RoundScoreContext.validate(raw,input);}catch(IOException expected){rejected++;return;}
        throw new AssertionError("invalid output accepted: "+raw);
    }
    public static void main(String[] args)throws Exception {
        ObjectNode input=input(),fresh=input.deepCopy();fresh.withObject("previous_ledger").putArray("facts");
        ObjectNode empty=JSON.createObjectNode();empty.putArray("behaviors");empty.putArray("upgrade_signals");empty.putArray("downgrade_signals");accepts(empty,input);
        accepts(fixture("新事实"),fresh);
        for(String rel:new String[]{"重复事实","升级事实","纠正事实"})accepts(fixture(rel),input);
        ObjectNode priced=fixture("新事实");ObjectNode signal=priced.withArray("upgrade_signals").addObject().put("level","LV4").put("name","主动问价");signal.set("evidence",priced.path("behaviors").get(0).path("evidence").deepCopy());accepts(priced,fresh);
        rejects("not JSON",input);rejects(empty+" {}",input);rejects("{\"behaviors\":[],\"behaviors\":[],\"upgrade_signals\":[],\"downgrade_signals\":[]}",input);
        ObjectNode n=empty.deepCopy();n.put("score",61);rejects(n.toString(),input);
        rejects(fixture("新事实").toString(),input);
        n=fixture("升级事实");((ObjectNode)n.path("behaviors").get(0)).put("related_fact_ref","invented");rejects(n.toString(),input);
        n=fixture("升级事实");((ObjectNode)n.path("behaviors").get(0)).put("fact_key","另一个商品的问题");rejects(n.toString(),input);
        ObjectNode inactive=input.deepCopy();((ObjectNode)inactive.path("previous_ledger").path("facts").get(0)).put("active",false);rejects(fixture("纠正事实").toString(),inactive);
        n=fixture("新事实");((ObjectNode)n.path("behaviors").get(0)).put("name","有效支付订单");rejects(n.toString(),fresh);
        n=priced.deepCopy();((ObjectNode)n.path("upgrade_signals").get(0)).put("level","LV5");rejects(n.toString(),fresh);
        n=priced.deepCopy();((ObjectNode)n.path("upgrade_signals").get(0)).put("name","明确购买");rejects(n.toString(),fresh);
        n=priced.deepCopy();((ObjectNode)n.path("upgrade_signals").get(0).path("evidence").get(0)).put("quote","我要两盒");rejects(n.toString(),fresh);
        n=priced.deepCopy();((ObjectNode)n.path("behaviors").get(0)).put("relationship","重复事实").put("related_fact_ref","f1");rejects(n.toString(),input);
        n=fixture("新事实");((ObjectNode)n.path("behaviors").get(0).path("evidence").get(0)).put("message_key","historical");rejects(n.toString(),fresh);
        n=fixture("新事实");((ObjectNode)n.path("behaviors").get(0).path("evidence").get(0)).put("quote","拼接的不存在原话");rejects(n.toString(),fresh);
        n=fixture("新事实");((ObjectNode)n.path("behaviors").get(0)).put("fact","字".repeat(513));rejects(n.toString(),fresh);
        n=fixture("新事实");((ObjectNode)n.path("behaviors").get(0)).put("fact_key","random-id-123");rejects(n.toString(),fresh);
        n=fixture("新事实");n.withArray("behaviors").add(n.path("behaviors").get(0).deepCopy());rejects(n.toString(),fresh);
        n=empty.deepCopy();n.put("behaviors","[]");rejects(n.toString(),input);
        ObjectNode assistant=input.deepCopy();assistant.withObject("current_message").put("role","assistant");rejects(empty.toString(),assistant);
        n=empty.deepCopy();n.withArray("downgrade_signals").addObject().put("name","拒绝营销").set("evidence",fixture("新事实").path("behaviors").get(0).path("evidence"));rejects(n.toString(),input);
        if(!RoundScoreContext.RULES.contains("主动问价+30")||!RoundScoreContext.RULES.contains("同源升级只补差")||!RoundScoreContext.RULES.contains("否定")||!RoundScoreContext.RULES.contains("不输出待核实状态"))throw new AssertionError("prompt missing rules");
        System.out.println("轮次计分输出契约通过："+accepted+"个合法fixture、"+rejected+"个拒绝fixture；未调用真实模型，不能替代语义验收。");
    }
}
