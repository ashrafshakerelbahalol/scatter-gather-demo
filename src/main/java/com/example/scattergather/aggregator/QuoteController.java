package com.example.scattergather.aggregator;

import java.time.Duration;
import java.util.Locale;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Pattern;

import org.springframework.web.bind.annotation.CrossOrigin;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@CrossOrigin // lets the "Try it out" page in docs/architecture call us; fine here because all data is fake
@RestController
@RequestMapping("/api/quotes")
class QuoteController {

    private static final String AIRPORT = "[A-Za-z]{3}";

    private final ScatterGatherService service;

    QuoteController(ScatterGatherService service) {
        this.service = service;
    }

    @GetMapping
    AggregatedQuotes quotes(@RequestParam @Pattern(regexp = AIRPORT) String origin,
                            @RequestParam @Pattern(regexp = AIRPORT) String destination,
                            @RequestParam(defaultValue = "1200") @Min(1) @Max(10_000) long timeoutMs) {
        return service.scatterGather(upper(origin), upper(destination), Duration.ofMillis(timeoutMs));
    }

    @GetMapping("/compare-sequential")
    ComparisonResult compare(@RequestParam @Pattern(regexp = AIRPORT) String origin,
                             @RequestParam @Pattern(regexp = AIRPORT) String destination,
                             @RequestParam(defaultValue = "1200") @Min(1) @Max(10_000) long timeoutMs) {
        var timeout = Duration.ofMillis(timeoutMs);
        var sequential = service.sequential(upper(origin), upper(destination), timeout);
        var parallel = service.scatterGather(upper(origin), upper(destination), timeout);
        double speedup = (double) sequential.elapsedMs() / Math.max(1, parallel.elapsedMs());
        return new ComparisonResult(sequential, parallel, Math.round(speedup * 100) / 100.0);
    }

    private static String upper(String airport) {
        return airport.toUpperCase(Locale.ROOT);
    }
}
