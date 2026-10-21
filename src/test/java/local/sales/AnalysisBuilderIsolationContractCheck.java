package local.sales;

import io.agentscope.core.message.Msg;
import io.agentscope.core.model.ChatResponse;
import io.agentscope.core.model.GenerateOptions;
import io.agentscope.core.model.Model;
import io.agentscope.core.model.ToolSchema;
import io.agentscope.harness.agent.HarnessAgent;
import java.lang.reflect.Field;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import reactor.core.publisher.Flux;

/** Exercises real SDK construction, including its middleware mutation, without model calls. */
public final class AnalysisBuilderIsolationContractCheck {
    record Built(String role, HarnessAgent.Builder builder, Object inner,
                 List<?> builderMiddleware, HarnessAgent agent, List<?> agentMiddleware) {}
    static void check(boolean value,String message) { if(!value)throw new AssertionError(message); }
    static Object field(Object instance,String name)throws Exception {
        Class<?> type=instance.getClass();
        while(type!=null) {
            try { Field f=type.getDeclaredField(name);f.setAccessible(true);return f.get(instance); }
            catch(NoSuchFieldException missing) { type=type.getSuperclass(); }
        }
        throw new NoSuchFieldException(name);
    }
    static <T> Set<T> identitySet() { return Collections.newSetFromMap(new IdentityHashMap<>()); }

    public static void main(String[] args)throws Exception {
        Path temp=Files.createTempDirectory("analysis-builder-isolation-");
        Path auth=temp.resolve("auth.json");
        Files.writeString(auth,"{\"base_url\":\"http://127.0.0.1:1\"}");
        AtomicInteger modelCalls=new AtomicInteger();
        Model neverCalled=new Model() {
            public Flux<ChatResponse> stream(List<Msg> messages,List<ToolSchema> tools,GenerateOptions options) {
                modelCalls.incrementAndGet();
                throw new AssertionError("construction must not invoke a model");
            }
            public String getModelName() { return "offline-construction-fixture"; }
            public int getContextWindowSize() { return 65536; }
        };
        HarnessServer app=new HarnessServer(new BusinessGateway(auth,"fixture",temp.resolve("receipts.json")),
                temp.resolve("store.json"),(a,b,c,d)->"unused fixture reply");
        var pool=Executors.newFixedThreadPool(6);
        List<Built> built=new ArrayList<>();
        try {
            var start=new CountDownLatch(1);
            var futures=new ArrayList<java.util.concurrent.Future<Built>>();
            for(int round=0;round<8;round++)for(String role:List.of("emotion","basic-info","purchase-intent")) {
                futures.add(pool.submit(()->{
                    start.await();
                    HarnessAgent.Builder builder=app.newAnalysisBuilder(role);
                    Object inner=field(builder,"inner");
                    check(field(builder,"agentId").equals(role+"-analyst"),role+" agent id retained");
                    check(field(builder,"workspace").equals(temp.resolve(role+"-workspace")),role+" workspace retained");
                    String expected=switch(role) {
                        case "emotion" -> EmotionContext.RULES;
                        case "basic-info" -> BasicInfoContext.RULES;
                        default -> PurchaseIntentContext.RULES;
                    };
                    check(field(inner,"sysPrompt").equals(expected),role+" prompt retained");
                    List<?> middleware=(List<?>)field(inner,"middlewares");
                    check(middleware.isEmpty(),role+" starts with no retained SDK middleware");
                    builder.model(neverCalled).modelResolver(ignored->neverCalled);
                    HarnessAgent agent=builder.build();
                    Object delegate=field(agent,"delegate");
                    return new Built(role,builder,inner,middleware,agent,(List<?>)field(delegate,"middlewares"));
                }));
            }
            start.countDown();
            for(var future:futures)built.add(future.get(90,TimeUnit.SECONDS));
            Set<Object> builders=identitySet(),inners=identitySet(),lists=identitySet(),agents=identitySet();
            Set<Object> builderMiddlewareObjects=identitySet();
            Map<String,List<String>> expectedClasses=new TreeMap<>();
            Map<String,Integer> counts=new TreeMap<>();
            for(Built row:built) {
                check(builders.add(row.builder()),"fresh outer builder");
                check(inners.add(row.inner()),"fresh inner SDK builder");
                check(lists.add(row.builderMiddleware()),"independent builder middleware list");
                check(agents.add(row.agent()),"independent agent");
                check(row.agentMiddleware()!=row.builderMiddleware(),"SDK snapshots middleware list");
                List<String> classes=row.builderMiddleware().stream().map(m->m.getClass().getName()).sorted().toList();
                check(!classes.isEmpty(),"real SDK installs middleware");
                List<String> prior=expectedClasses.putIfAbsent(row.role(),classes);
                check(prior==null||prior.equals(classes),row.role()+" middleware classes/count stay stable across builds");
                for(Object middleware:row.builderMiddleware()) {
                    check(builderMiddlewareObjects.add(middleware),"middleware instance shared across request agents");
                    check(row.agentMiddleware().stream().anyMatch(v->v==middleware),"SDK snapshots preserve middleware references");
                }
                counts.merge(row.role(),1,Integer::sum);
            }
            check(modelCalls.get()==0,"zero model calls");
            check(built.size()==24,"24 successful real SDK builds");
            System.out.println("PASS real SDK parallel construction: "+counts+"; independent builders, inner builders, middleware lists/instances; stable middleware classes/counts; model_calls=0");
            for(var item:expectedClasses.entrySet())System.out.println(item.getKey()+" middleware_count="+item.getValue().size()+" "+item.getValue());
        } finally {
            for(Built row:built)row.agent().close();
            pool.shutdownNow();app.shutdown();
        }
    }
}
