package local.sales;

public final class EmotionContextContractCheck {
    public static void main(String[] args) throws Exception {
        String raw="{\"emotion_summary\":{\"text\":\"焦虑\",\"evidence\":\"还没好\"},\"confidence\":0.8,\"response_guidance\":\"先回应担忧\"}";
        var emotion=EmotionContext.validate(raw,"怎么还没好","turn-2");
        String input=EmotionContext.inject("历史：我叫小林\n当前：怎么还没好",emotion);
        if(!input.contains("我叫小林")||!input.contains("怎么还没好")||!input.contains("turn-2"))throw new AssertionError("history and original message must survive injection");
        for(String invalid:new String[]{raw.replace("还没好","我很害怕"),raw.replace("0.8","1.8"),raw.replace("焦虑","编造标签"),"not json"}) {
            try {EmotionContext.validate(invalid,"怎么还没好","turn-2");throw new AssertionError("invalid analysis accepted");}
            catch(java.io.IOException expected) {}
        }
        if(!EmotionContext.validate(raw,"还没好","turn-3").path("request_id").asText().equals("turn-3"))throw new AssertionError("turn identity");
        String defaultCalm="{\"emotion_summary\":{\"text\":\"平静\",\"evidence\":null},\"confidence\":0,\"response_guidance\":\"客观回应当前问题\"}";
        var calm=EmotionContext.validate(defaultCalm,"现在有时间了，继续刚才没回答的问题。","default-calm");
        if(!calm.path("emotion_summary").path("text").asText().equals("平静")
                ||!calm.path("emotion_summary").path("evidence").isNull())throw new AssertionError("insufficient cues default to calm without invented evidence");
        for(String invalid:new String[]{defaultCalm.replace("\"confidence\":0","\"confidence\":0.7"),
                defaultCalm.replace("平静","焦虑"),defaultCalm.replace("\"text\":\"平静\"","\"text\":null"),defaultCalm.replace("\"evidence\":null","\"evidence\":\"\""),
                defaultCalm.replace("\"evidence\":null","\"evidence\":\"历史原文\"")}) {
            try {EmotionContext.validate(invalid,"现在有时间了","bad-default");throw new AssertionError("invalid default calm accepted");}
            catch(java.io.IOException expected) {}
        }
        EmotionContext.validate(defaultCalm,
                "我很开心，也很难过，两种感觉一样强。","ambiguous-dominant");
        if(!EmotionContext.RULES.contains("信息不足时默认平静")
                ||!EmotionContext.RULES.contains("默认平静是信息不足或无法确定主导情绪时的分类约定"))throw new AssertionError("default-calm rule and examples missing");
        System.out.println("情绪契约检查通过：信息不足默认平静且无证据/零置信度，多情绪无法确定主导也默认平静；保留原文与逐轮绑定，拒绝无效证据及格式。");
    }
}
