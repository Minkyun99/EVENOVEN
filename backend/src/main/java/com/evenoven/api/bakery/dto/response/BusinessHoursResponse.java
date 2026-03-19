package com.evenoven.api.bakery.dto.response;

import lombok.Builder;

@Builder
public record BusinessHoursResponse(

        String monday,
        String tuesday,
        String wednesday,
        String thursday,
        String friday,
        String saturday,
        String sunday

) {}