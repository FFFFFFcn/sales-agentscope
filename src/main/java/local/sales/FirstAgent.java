package local.sales;

import io.agentscope.core.agent.RuntimeContext;
import io.agentscope.core.message.Msg;
import io.agentscope.core.message.UserMessage;
import io.agentscope.harness.agent.HarnessAgent;
import java.nio.file.Path;
import java.time.Duration;
import java.util.Scanner;

/** Local development entry point based on the official HarnessAgent quickstart. */
public final class FirstAgent {
    public static void main(String[] args) {
        String key = System.getenv("DASHSCOPE_API_KEY");
        if (key == null || key.isBlank()) {
            System.err.println("请先设置 DASHSCOPE_API_KEY，然后运行 ./mvnw -q compile exec:java");
            System.exit(1);
        }

        HarnessAgent.Builder builder = HarnessAgent.builder()
                .name("local-assistant")
                .agentId("local-assistant")
                .sysPrompt("你是一个帮助用户做笔记的助手。用简洁的中文回答。")
                .model(HarnessModels.resolve("dashscope:qwen-plus")).modelResolver(HarnessModels::resolve)
                .workspace(Path.of(".agentscope/workspace"));

        if (args.length > 0 && "--check".equals(args[0])) {
            try (HarnessAgent agent = builder.build()) {
                System.out.println("HarnessAgent 构建成功；本次未调用模型。");
            }
            return;
        }

        RuntimeContext context = RuntimeContext.builder()
                .userId("local-user").sessionId("dev-session").build();

        if (args.length > 0 && "--demo".equals(args[0])) {
            reply(builder, context, "我叫天宇，今天准备一个技术分享。");
            reply(builder, context, "我叫什么？今天要干什么？");
            return;
        }

        System.out.println("输入消息开始对话，输入 /exit 退出。相同会话会保留历史记录。");
        try (Scanner scanner = new Scanner(System.in)) {
            while (scanner.hasNextLine()) {
                String input = scanner.nextLine().trim();
                if ("/exit".equals(input)) break;
                if (!input.isEmpty()) reply(builder, context, input);
            }
        }
    }

    private static void reply(HarnessAgent.Builder builder, RuntimeContext context, String input) {
        try (HarnessAgent agent = builder.build()) {
            Msg result = agent.call(new UserMessage(input), context).block(Duration.ofMinutes(2));
            if (result == null) throw new IllegalStateException("模型未返回消息");
            System.out.println(result.getTextContent());
        }
    }
}
