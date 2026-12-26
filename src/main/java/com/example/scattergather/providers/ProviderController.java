package com.example.scattergather.providers;

import java.math.BigDecimal;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ThreadLocalRandom;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.CrossOrigin;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import com.example.scattergather.providers.ProviderProperties.Behaviour;

/**
 * Stands in for three separate airline systems. The aggregator only knows them by URL,
 * so nothing here is shared with the aggregator package.
 */
@CrossOrigin // lets the "Try it out" page in docs/architecture call us; fine here because all data is fake
@RestController
class ProviderController {

    private final ProviderProperties properties;

    ProviderController(ProviderProperties properties) {
        this.properties = properties;
    }

    @GetMapping("/providers/{id}/quotes")
    List<FlightQuote> quotes(@PathVariable String id, @RequestParam String origin, @RequestParam String destination)
            throws InterruptedException {
        Behaviour behaviour = properties.providers().get(id);
        if (behaviour == null) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Unknown provider " + id);
        }

        Thread.sleep(behaviour.latency().toMillis()
                + ThreadLocalRandom.current().nextLong(behaviour.jitter().toMillis() + 1));

        if (happens(behaviour.failureRate())) {
            throw new ResponseStatusException(HttpStatus.INTERNAL_SERVER_ERROR, "Simulated failure");
        }
        if (happens(behaviour.emptyRate())) {
            return List.of();
        }

        String prefix = id.substring(id.length() - 1).toUpperCase(Locale.ROOT);
        BigDecimal base = behaviour.basePrice();
        BigDecimal secondPrice = happens(behaviour.partialRate()) ? null : base.add(new BigDecimal("45.50"));
        return List.of(
                new FlightQuote(prefix + "101", base, "USD"),
                new FlightQuote(prefix + "205", secondPrice, "USD"));
    }

    private static boolean happens(double rate) {
        return ThreadLocalRandom.current().nextDouble() < rate;
    }

    record FlightQuote(String flightNumber, BigDecimal price, String currency) {
    }
}
