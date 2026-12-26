package com.example.scattergather;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;

@SpringBootApplication
@ConfigurationPropertiesScan
public class ScatterGatherApplication {

    public static void main(String[] args) {
        SpringApplication.run(ScatterGatherApplication.class, args);
    }
}
