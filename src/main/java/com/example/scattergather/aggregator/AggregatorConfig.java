package com.example.scattergather.aggregator;

import java.net.http.HttpClient;
import java.util.List;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;

@Configuration
class AggregatorConfig {

    /**
     * A pool used only for provider calls. Without it, supplyAsync would use the JVM-wide common pool,
     * which is sized for CPU work and would be blocked by slow HTTP calls.
     */
    @Bean
    ThreadPoolTaskExecutor scatterPool(AggregatorProperties properties) {
        var pool = new ThreadPoolTaskExecutor();
        pool.setCorePoolSize(properties.poolSize());
        pool.setMaxPoolSize(properties.poolSize());
        pool.setQueueCapacity(properties.queueCapacity());
        pool.setThreadNamePrefix("scatter-");
        return pool;
    }

    @Bean
    List<QuoteProvider> quoteProviders(AggregatorProperties properties) {
        var httpClient = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).build();
        return properties.providers().stream()
                .<QuoteProvider>map(p -> new HttpQuoteProvider(p.name(), p.url(), httpClient))
                .toList();
    }
}
