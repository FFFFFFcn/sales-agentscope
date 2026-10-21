package local.sales;

import io.agentscope.core.model.Model;
import io.agentscope.core.model.GenerateOptions;
import io.agentscope.core.model.ModelCreationContext;
import io.agentscope.core.model.ModelRegistry;

/** Explicit provider configuration shared by every Harness model. */
final class HarnessModels {
    private HarnessModels() {}

    static Model resolveBasicInfo(String modelId) {
        return ModelRegistry.resolve(modelId, ModelCreationContext.builder()
                .enableThinking(false)
                .component(GenerateOptions.class, GenerateOptions.builder().temperature(0.1).build())
                .build());
    }

    static Model resolveEmotion(String modelId) {
        return ModelRegistry.resolve(modelId, ModelCreationContext.builder()
                .enableThinking(false)
                .component(GenerateOptions.class, GenerateOptions.builder().temperature(0.1).build())
                .build());
    }

    static Model resolvePurchaseIntent(String modelId) {
        return ModelRegistry.resolve(modelId, ModelCreationContext.builder()
                .enableThinking(false)
                .component(GenerateOptions.class, GenerateOptions.builder().temperature(0.1).build())
                .build());
    }

    static Model resolveConcern(String modelId) {
        return ModelRegistry.resolve(modelId, ModelCreationContext.builder()
                .enableThinking(false)
                .component(GenerateOptions.class, GenerateOptions.builder().temperature(0.1).build())
                .build());
    }

    static Model resolve(String modelId) {
        return ModelRegistry.resolve(modelId, ModelCreationContext.builder()
                .enableThinking(false).build());
    }
}
