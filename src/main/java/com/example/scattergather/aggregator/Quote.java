package com.example.scattergather.aggregator;

import java.math.BigDecimal;

public record Quote(String provider, String flightNumber, String origin, String destination,
                    BigDecimal price, String currency) {
}
