/* RainCast AI - Frontend JavaScript (Vanilla JS + Fetch API) */

document.addEventListener("DOMContentLoaded", () => {
  const homeForm = document.getElementById("weatherSearchForm");
  if (homeForm) {
    setupHomeWeatherPage(homeForm);
  }

  const forecastForm = document.getElementById("forecastSearchForm");
  if (forecastForm) {
    setupForecastPage(forecastForm);
  }

  const rainAlertForm = document.getElementById("rainAlertSearchForm");
  if (rainAlertForm) {
    setupRainAlertPage(rainAlertForm);
  }
});

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function showElement(el) {
  if (el) el.classList.remove("d-none");
}

function hideElement(el) {
  if (el) el.classList.add("d-none");
}

function setActiveCityButton(city) {
  const buttons = document.querySelectorAll(".rc-city-btn");
  const normalized = (city || "").trim().toLowerCase();
  buttons.forEach((btn) => {
    const btnCity = (btn.dataset.city || "").trim().toLowerCase();
    btn.classList.toggle("active", btnCity === normalized);
  });
}

function clearInputCoords(inputEl) {
  if (!inputEl) return;
  delete inputEl.dataset.lat;
  delete inputEl.dataset.lon;
}

function buildLocationQuery(city, inputEl) {
  let query = `city=${encodeURIComponent(city)}`;
  if (inputEl && inputEl.dataset.lat && inputEl.dataset.lon) {
    query += `&lat=${encodeURIComponent(inputEl.dataset.lat)}&lon=${encodeURIComponent(inputEl.dataset.lon)}`;
  }
  return query;
}

function attachLocationAutocomplete(inputEl, dropdownEl, onSelect) {
  if (!inputEl || !dropdownEl) return;

  let debounceTimer = null;
  let activeIndex = -1;
  let currentItems = [];
  let requestCounter = 0;

  function closeDropdown() {
    dropdownEl.innerHTML = "";
    hideElement(dropdownEl);
    activeIndex = -1;
    currentItems = [];
  }

  function selectItem(item) {
    inputEl.value = item.name;
    inputEl.dataset.lat = item.lat;
    inputEl.dataset.lon = item.lon;
    closeDropdown();
    onSelect(item.name);
  }

  function updateActiveHighlight() {
    const nodes = dropdownEl.querySelectorAll(".rc-suggestion-item");
    nodes.forEach((node, idx) => {
      node.classList.toggle("active", idx === activeIndex);
    });
  }

  function renderSuggestions(items) {
    currentItems = items || [];
    activeIndex = -1;
    dropdownEl.innerHTML = "";

    if (currentItems.length === 0) {
      hideElement(dropdownEl);
      return;
    }

    currentItems.forEach((item) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "rc-suggestion-item";
      btn.setAttribute("role", "option");

      const fullAddr = item.formatted_address || (item.state ? `${item.state}, India` : "India");
      const typeLabel = item.place_type || "Location";
      btn.innerHTML = `
        <div class="d-flex justify-content-between align-items-center gap-2">
          <span>
            <i class="bi bi-geo-alt text-primary me-2" aria-hidden="true"></i>
            <span class="rc-suggestion-name">${escapeHtml(item.name)}</span>
          </span>
          <span class="rc-suggestion-type">${escapeHtml(typeLabel)}</span>
        </div>
        <span class="rc-suggestion-sub">${escapeHtml(fullAddr)}</span>
      `;

      btn.addEventListener("mousedown", (event) => {
        event.preventDefault();
        selectItem(item);
      });

      dropdownEl.appendChild(btn);
    });

    showElement(dropdownEl);
  }

  inputEl.addEventListener("input", () => {
    clearInputCoords(inputEl);
    const query = inputEl.value.trim();

    if (debounceTimer) clearTimeout(debounceTimer);
    if (query.length < 2) {
      closeDropdown();
      return;
    }

    const thisRequest = ++requestCounter;
    debounceTimer = setTimeout(async () => {
      try {
        const resp = await fetch(`/api/suggest?q=${encodeURIComponent(query)}`);
        if (!resp.ok || thisRequest !== requestCounter) return;
        const data = await resp.json();
        if (thisRequest !== requestCounter) return;
        renderSuggestions(data.suggestions || []);
      } catch (_err) {
        closeDropdown();
      }
    }, 250);
  });

  inputEl.addEventListener("keydown", (event) => {
    if (dropdownEl.classList.contains("d-none") || currentItems.length === 0) {
      return;
    }

    if (event.key === "ArrowDown") {
      event.preventDefault();
      activeIndex = (activeIndex + 1) % currentItems.length;
      updateActiveHighlight();
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      activeIndex = activeIndex <= 0 ? currentItems.length - 1 : activeIndex - 1;
      updateActiveHighlight();
    } else if (event.key === "Enter" && activeIndex >= 0) {
      event.preventDefault();
      selectItem(currentItems[activeIndex]);
    } else if (event.key === "Escape") {
      closeDropdown();
    }
  });

  document.addEventListener("click", (event) => {
    if (!inputEl.contains(event.target) && !dropdownEl.contains(event.target)) {
      closeDropdown();
    }
  });
}

function buildTodayWeatherSummary(weather) {
  const cond = String(weather.condition || "").toLowerCase();
  const desc = String(weather.description || "Current conditions").toLowerCase();
  const clouds = weather.cloud_coverage;
  const rain1h = weather.actual_rain_1h_mm;
  const rain3h = weather.actual_rain_3h_mm;
  const humidity = weather.humidity;

  if ((rain1h !== null && rain1h > 0) || (rain3h !== null && rain3h > 0)) {
    const amount = rain1h > 0 ? `${rain1h} mm` : `${rain3h} mm`;
    return `Light to moderate rainfall (${amount}) is currently recorded in ${weather.city} under ${desc} conditions.`;
  }
  if (cond.includes("thunderstorm") || cond.includes("rain") || cond.includes("drizzle")) {
    return `Wet weather conditions (${weather.description}) are currently reported across ${weather.city}.`;
  }
  if (clouds !== null && clouds >= 70) {
    return `Cloudy conditions (${clouds}% cloud cover) are currently observed with ${desc}.`;
  }
  if (clouds !== null && clouds >= 35) {
    return `Partly cloudy skies (${clouds}% cloud cover) with ${desc} and ${humidity ?? "--"}% humidity.`;
  }
  if (cond === "clear" || (clouds !== null && clouds < 35)) {
    return `Weather conditions are expected to remain mostly clear with ${desc} in ${weather.city}.`;
  }
  return `Current conditions show ${desc} with relative humidity at ${humidity ?? "--"}%.`;
}

function setupHomeWeatherPage(form) {
  const cityInput = document.getElementById("cityInput");
  const suggestionsBox = document.getElementById("citySuggestions");
  const loadingBox = document.getElementById("weatherLoading");
  const errorBox = document.getElementById("weatherError");
  const noticeBox = document.getElementById("weatherNotice");
  const dashboard = document.getElementById("weatherDashboard");
  const introBox = document.getElementById("weatherIntro");

  async function fetchWeatherAndPrediction(city) {
    const trimmed = (city || "").trim();
    if (!trimmed) {
      errorBox.textContent = "Please enter an Indian city, town, or PIN code.";
      showElement(errorBox);
      return;
    }

    if (suggestionsBox) hideElement(suggestionsBox);
    hideElement(errorBox);
    hideElement(noticeBox);
    hideElement(dashboard);
    hideElement(introBox);
    showElement(loadingBox);
    setActiveCityButton(trimmed);

    try {
      const locationQuery = buildLocationQuery(trimmed, cityInput);
      const response = await fetch(`/api/predict?${locationQuery}`);
      const data = await response.json();

      if (!response.ok || data.status !== "ok") {
        throw new Error(data.error || "Unable to fetch weather data.");
      }

      if (data.weather && data.weather.api_notice && noticeBox) {
        noticeBox.textContent = data.weather.api_notice;
        showElement(noticeBox);
      }

      // Optionally enrich expected 3-hour rainfall from the existing /api/forecast endpoint if live rain is 0
      let nextSlotRainMm = null;
      try {
        const coords = data.weather && data.weather.coordinates;
        const fcQuery =
          coords && coords.lat != null && coords.lon != null
            ? `city=${encodeURIComponent(data.weather.city)}&lat=${encodeURIComponent(coords.lat)}&lon=${encodeURIComponent(coords.lon)}`
            : locationQuery;
        const fcResp = await fetch(`/api/forecast?${fcQuery}`);
        if (fcResp.ok) {
          const fcData = await fcResp.json();
          const firstSlot = fcData.forecast && fcData.forecast.items && fcData.forecast.items[0];
          if (firstSlot && firstSlot.rain_3h_mm !== null && firstSlot.rain_3h_mm !== undefined) {
            nextSlotRainMm = firstSlot.rain_3h_mm;
          }
        }
      } catch (_fcErr) {
        nextSlotRainMm = null;
      }

      renderHomeDashboard(data.weather, data.prediction, nextSlotRainMm);
      showElement(dashboard);
    } catch (err) {
      errorBox.textContent = err.message || "An unexpected error occurred.";
      showElement(errorBox);
    } finally {
      hideElement(loadingBox);
    }
  }

  attachLocationAutocomplete(cityInput, suggestionsBox, fetchWeatherAndPrediction);

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    fetchWeatherAndPrediction(cityInput.value);
  });

  document.querySelectorAll(".rc-city-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const city = btn.dataset.city;
      clearInputCoords(cityInput);
      cityInput.value = city;
      fetchWeatherAndPrediction(city);
    });
  });

  const initialCity = form.dataset.initialCity;
  if (initialCity) {
    cityInput.value = initialCity;
    fetchWeatherAndPrediction(initialCity);
  }
}

function renderHomeDashboard(weather, prediction, nextSlotRainMm = null) {
  // Header & Summary
  document.getElementById("resCityTitle").textContent = `${weather.city}, India`;
  document.getElementById("resObservedAt").textContent = `Observed: ${weather.observed_at} (${weather.season})`;
  document.getElementById("resDescription").textContent = weather.description;

  const dataSourceEl = document.getElementById("resDataSource");
  if (dataSourceEl) {
    dataSourceEl.textContent = weather.data_source || "Live Weather API";
  }

  const coordsEl = document.getElementById("resCoords");
  if (coordsEl && weather.coordinates && weather.coordinates.lat != null && weather.coordinates.lon != null) {
    coordsEl.textContent = `Coordinates: ${Number(weather.coordinates.lat).toFixed(2)}°N, ${Number(weather.coordinates.lon).toFixed(2)}°E`;
  } else if (coordsEl) {
    coordsEl.textContent = "";
  }

  const iconEl = document.getElementById("resWeatherIcon");
  if (weather.icon) {
    iconEl.src = `https://openweathermap.org/img/wn/${weather.icon}@2x.png`;
    iconEl.alt = weather.description;
    iconEl.classList.remove("d-none");
  } else {
    iconEl.classList.add("d-none");
  }

  // Core Weather Readings
  document.getElementById("resTemp").textContent =
    weather.temperature !== null ? `${weather.temperature} °C` : "N/A";
  const feelsText = weather.feels_like !== null ? `${weather.feels_like} °C` : "N/A";
  document.getElementById("resFeelsLike").textContent =
    weather.feels_like !== null ? `Feels like ${feelsText}` : "";
  const feelsMetricEl = document.getElementById("resFeelsLikeMetric");
  if (feelsMetricEl) feelsMetricEl.textContent = feelsText;

  document.getElementById("resHumidity").textContent =
    weather.humidity !== null ? `${weather.humidity}%` : "N/A";
  document.getElementById("resWind").textContent =
    weather.wind_speed !== null ? `${weather.wind_speed} km/h` : "N/A";
  document.getElementById("resWindDir").textContent =
    weather.wind_direction ? `Direction: ${weather.wind_direction}` : "Direction: Calm / N/A";
  document.getElementById("resPressure").textContent =
    weather.pressure !== null ? `${weather.pressure} hPa` : "N/A";
  document.getElementById("resClouds").textContent =
    weather.cloud_coverage !== null ? `${weather.cloud_coverage}%` : "N/A";
  document.getElementById("resDewPoint").textContent =
    prediction.dew_point_used !== null ? `${prediction.dew_point_used} °C` : "N/A";

  const dewSourceEl = document.getElementById("resDewPointSource");
  if (dewSourceEl) {
    dewSourceEl.textContent = weather.dew_point_source || "Derived (Magnus)";
  }

  // Today's Weather Summary
  const todaySummaryEl = document.getElementById("resTodaySummary");
  if (todaySummaryEl) {
    todaySummaryEl.textContent = buildTodayWeatherSummary(weather);
  }

  // Featured ML Rain Prediction
  const badgeEl = document.getElementById("resPredBadge");
  badgeEl.textContent = prediction.prediction;
  badgeEl.className = prediction.is_rain_likely ? "rc-badge-rain" : "rc-badge-clear";

  const predHeadlineEl = document.getElementById("resPredHeadline");
  const predIconEl = document.getElementById("resPredIcon");
  const predContextEl = document.getElementById("resPredLocationContext");

  if (prediction.is_rain_likely) {
    if (predHeadlineEl) {
      predHeadlineEl.textContent = "Rain Expected";
      predHeadlineEl.className = "h4 fw-bold text-primary mb-1";
    }
    if (predIconEl) {
      predIconEl.className = "bi bi-cloud-rain-heavy-fill fs-1 text-primary";
    }
  } else {
    if (predHeadlineEl) {
      predHeadlineEl.textContent = "No Rain Expected";
      predHeadlineEl.className = "h4 fw-bold text-success mb-1";
    }
    if (predIconEl) {
      predIconEl.className =
        weather.cloud_coverage !== null && weather.cloud_coverage >= 55
          ? "bi bi-cloud-sun-fill fs-1 text-primary"
          : "bi bi-sun-fill fs-1 text-warning";
    }
  }

  if (predContextEl) {
    predContextEl.textContent = `Current-condition prediction for ${weather.city}`;
  }

  const probEl = document.getElementById("resPredProb");
  probEl.textContent = `${prediction.probability}%`;

  const barEl = document.getElementById("resProbBar");
  barEl.style.width = `${prediction.probability}%`;
  barEl.setAttribute("aria-valuenow", prediction.probability);
  barEl.className = prediction.is_rain_likely
    ? "progress-bar bg-primary"
    : "progress-bar bg-success";

  const thresholdEl = document.getElementById("resPredThreshold");
  if (thresholdEl && prediction.threshold_pct != null) {
    thresholdEl.textContent = `Model decision threshold: ${prediction.threshold_pct}%`;
  }

  // Observed / Forecast Rainfall (API, never fabricated)
  const actualRainEl = document.getElementById("resActualRain");
  const rainNoteEl = document.getElementById("resRainNote");
  const sourceLabel = weather.data_source || "Weather API";

  if (weather.actual_rain_1h_mm !== null && weather.actual_rain_1h_mm !== undefined) {
    actualRainEl.textContent = `${weather.actual_rain_1h_mm} mm`;
    if (rainNoteEl) rainNoteEl.textContent = `Observed last 1h (${sourceLabel})`;
  } else if (weather.actual_rain_3h_mm !== null && weather.actual_rain_3h_mm !== undefined) {
    actualRainEl.textContent = `${weather.actual_rain_3h_mm} mm`;
    if (rainNoteEl) rainNoteEl.textContent = `Observed last 3h (${sourceLabel})`;
  } else if (nextSlotRainMm !== null) {
    actualRainEl.textContent = `${nextSlotRainMm} mm`;
    if (rainNoteEl) rainNoteEl.textContent = "Expected in upcoming 3h window (Forecast API)";
  } else {
    actualRainEl.textContent = "0 mm";
    if (rainNoteEl) rainNoteEl.textContent = `No active rainfall reported (${sourceLabel})`;
  }

  document.getElementById("resPredModel").textContent = `Model: ${prediction.model_used}`;
  document.getElementById("resPredExplanation").textContent = prediction.explanation;

  const forecastLink = document.getElementById("goToForecastBtn");
  if (forecastLink) {
    forecastLink.href = `/forecast?city=${encodeURIComponent(weather.city)}`;
  }
  const alertLink = document.getElementById("goToAlertBtn");
  if (alertLink) {
    alertLink.href = `/rain-alert?city=${encodeURIComponent(weather.city)}`;
  }
}

function summarizeDailyForecast(items) {
  const groups = new Map();

  items.forEach((item) => {
    const key = item.date_label || "Day";
    if (!groups.has(key)) {
      groups.set(key, []);
    }
    groups.get(key).push(item);
  });

  const summaries = [];
  for (const [dateLabel, dayItems] of groups.entries()) {
    const temps = dayItems
      .map((entry) => Number(entry.temperature))
      .filter((val) => Number.isFinite(val));
    const maxTemp = temps.length ? Math.round(Math.max(...temps) * 10) / 10 : null;
    const minTemp = temps.length ? Math.round(Math.min(...temps) * 10) / 10 : null;

    // Prefer a midday entry (12:00 PM / 03:00 PM) for representative icon/condition
    const midday =
      dayItems.find((entry) => entry.time_label === "12:00 PM" || entry.time_label === "03:00 PM") ||
      dayItems[Math.floor(dayItems.length / 2)] ||
      dayItems[0];

    summaries.push({
      dateLabel,
      maxTemp,
      minTemp,
      icon: midday ? midday.icon : "",
      description: midday ? midday.description : "Unavailable",
    });
    if (summaries.length >= 5) break;
  }

  return summaries;
}

function setupForecastPage(form) {
  const cityInput = document.getElementById("forecastCityInput");
  const suggestionsBox = document.getElementById("forecastSuggestions");
  const introBox = document.getElementById("forecastIntro");
  const loadingBox = document.getElementById("forecastLoading");
  const errorBox = document.getElementById("forecastError");
  const noticeBox = document.getElementById("forecastNotice");
  const resultsBox = document.getElementById("forecastResults");
  const fiveDayGrid = document.getElementById("fiveDayForecastGrid");
  const hourlyStrip = document.getElementById("hourlyForecastStrip");
  const titleEl = document.getElementById("forecastCityTitle");
  const dataSourceEl = document.getElementById("forecastDataSource");

  async function fetchForecast(city) {
    const trimmed = (city || "").trim();
    if (!trimmed) {
      errorBox.textContent = "Please enter an Indian city, town, or PIN code.";
      showElement(errorBox);
      return;
    }

    if (suggestionsBox) hideElement(suggestionsBox);
    hideElement(errorBox);
    hideElement(noticeBox);
    hideElement(resultsBox);
    hideElement(introBox);
    showElement(loadingBox);
    setActiveCityButton(trimmed);

    try {
      const locationQuery = buildLocationQuery(trimmed, cityInput);
      const [fcResp, weatherResp] = await Promise.all([
        fetch(`/api/forecast?${locationQuery}`),
        fetch(`/api/weather?${locationQuery}`).catch(() => null),
      ]);

      const fcData = await fcResp.json();
      if (!fcResp.ok || fcData.status !== "ok") {
        throw new Error(fcData.error || "Unable to fetch forecast data.");
      }

      let currentWeather = null;
      if (weatherResp && weatherResp.ok) {
        const wJson = await weatherResp.json().catch(() => null);
        if (wJson && wJson.status === "ok") {
          currentWeather = wJson.weather;
        }
      }

      const forecast = fcData.forecast;
      if (forecast && forecast.api_notice && noticeBox) {
        noticeBox.textContent = forecast.api_notice;
        showElement(noticeBox);
      }

      titleEl.textContent = `${forecast.city}, India`;
      if (dataSourceEl) {
        dataSourceEl.textContent = forecast.data_source || "Forecast API";
      }

      const toHomeBtn = document.getElementById("forecastToHomeBtn");
      if (toHomeBtn) toHomeBtn.href = `/?city=${encodeURIComponent(forecast.city)}`;
      const toAlertBtn = document.getElementById("forecastToAlertBtn");
      if (toAlertBtn) toAlertBtn.href = `/rain-alert?city=${encodeURIComponent(forecast.city)}`;

      // 1. 5-Day Forecast Cards
      fiveDayGrid.innerHTML = "";
      const dailyCards = summarizeDailyForecast(forecast.items || []);
      dailyCards.forEach((day) => {
        const col = document.createElement("div");
        col.className = "col";
        col.innerHTML = `
          <div class="rc-day-card text-center d-flex flex-column justify-content-between">
            <div class="fw-semibold text-dark mb-1">${escapeHtml(day.dateLabel)}</div>
            <div class="my-1">
              ${
                day.icon
                  ? `<img src="https://openweathermap.org/img/wn/${encodeURIComponent(day.icon)}@2x.png" alt="${escapeHtml(day.description)}" width="54" height="54">`
                  : `<i class="bi bi-cloud-sun fs-2 text-primary" aria-hidden="true"></i>`
              }
            </div>
            <div class="small text-secondary mb-2">${escapeHtml(day.description)}</div>
            <div class="d-flex justify-content-center align-items-baseline gap-2">
              <span class="fw-bold text-dark">${day.maxTemp !== null ? `${escapeHtml(day.maxTemp)}°` : "N/A"}</span>
              <span class="small text-muted">${day.minTemp !== null ? `${escapeHtml(day.minTemp)}°` : ""}</span>
            </div>
            <div class="small text-muted" style="font-size: 0.74rem;">Max / Min</div>
          </div>
        `;
        fiveDayGrid.appendChild(col);
      });

      // 2. Hourly Forecast Strip (next 12 intervals = 36 hours)
      hourlyStrip.innerHTML = "";
      const hourlySlots = (forecast.items || []).slice(0, 12);
      hourlySlots.forEach((item) => {
        const popAvailable =
          item.rain_probability_pct !== null && item.rain_probability_pct !== undefined;
        const card = document.createElement("div");
        card.className = "rc-hourly-item";
        card.innerHTML = `
          <div class="small fw-semibold text-dark">${escapeHtml(item.time_label)}</div>
          <div class="text-muted" style="font-size: 0.74rem;">${escapeHtml(item.date_label)}</div>
          <div class="my-1">
            ${
              item.icon
                ? `<img src="https://openweathermap.org/img/wn/${encodeURIComponent(item.icon)}.png" alt="${escapeHtml(item.description)}" width="42" height="42">`
                : `<i class="bi bi-cloud fs-4 text-primary" aria-hidden="true"></i>`
            }
          </div>
          <div class="fw-bold text-dark mb-1">${escapeHtml(item.temperature ?? "N/A")} °C</div>
          ${
            popAvailable
              ? `<div class="small text-primary"><i class="bi bi-droplet-fill me-1" aria-hidden="true"></i>${escapeHtml(item.rain_probability_pct)}%</div>`
              : `<div class="small text-muted">${escapeHtml(item.description)}</div>`
          }
        `;
        hourlyStrip.appendChild(card);
      });

      // 3. Additional Weather Details (prefer live weather, fallback to first forecast slot)
      const firstSlot = (forecast.items && forecast.items[0]) || {};
      const hum = currentWeather && currentWeather.humidity != null ? currentWeather.humidity : firstSlot.humidity;
      const wind = currentWeather && currentWeather.wind_speed != null ? currentWeather.wind_speed : firstSlot.wind_speed;
      const feels =
        currentWeather && currentWeather.feels_like != null
          ? currentWeather.feels_like
          : currentWeather && currentWeather.temperature != null
            ? currentWeather.temperature
            : firstSlot.temperature;
      const pressure = currentWeather && currentWeather.pressure != null ? currentWeather.pressure : firstSlot.pressure;

      document.getElementById("fcHumidity").textContent = hum != null ? `${hum}%` : "N/A";
      document.getElementById("fcWind").textContent = wind != null ? `${wind} km/h` : "N/A";
      document.getElementById("fcFeelsLike").textContent = feels != null ? `${feels} °C` : "N/A";
      document.getElementById("fcPressure").textContent = pressure != null ? `${pressure} hPa` : "N/A";

      // Show Sunrise & Sunset only if supplied by the API
      const sunriseCol = document.getElementById("fcSunriseCol");
      const sunsetCol = document.getElementById("fcSunsetCol");
      if (currentWeather && currentWeather.sunrise) {
        document.getElementById("fcSunrise").textContent = currentWeather.sunrise;
        showElement(sunriseCol);
      } else {
        hideElement(sunriseCol);
      }
      if (currentWeather && currentWeather.sunset) {
        document.getElementById("fcSunset").textContent = currentWeather.sunset;
        showElement(sunsetCol);
      } else {
        hideElement(sunsetCol);
      }

      showElement(resultsBox);
    } catch (err) {
      errorBox.textContent = err.message || "An unexpected error occurred.";
      showElement(errorBox);
    } finally {
      hideElement(loadingBox);
    }
  }

  attachLocationAutocomplete(cityInput, suggestionsBox, fetchForecast);

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    fetchForecast(cityInput.value);
  });

  document.querySelectorAll(".rc-city-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const city = btn.dataset.city;
      clearInputCoords(cityInput);
      cityInput.value = city;
      fetchForecast(city);
    });
  });

  const initialCity = form.dataset.initialCity;
  if (initialCity) {
    cityInput.value = initialCity;
    fetchForecast(initialCity);
  }
}

function classifyRainAlertDisplay(alertData) {
  if (!alertData || alertData.alert_level === "unavailable") {
    return {
      label: "Forecast Unavailable",
      iconClass: "bi bi-question-circle fs-2 text-secondary flex-shrink-0",
    };
  }

  const slots = alertData.upcoming_slots || [];
  const maxSlotRain = slots.reduce((best, slot) => {
    const val = Number(slot.rain_3h_mm);
    return Number.isFinite(val) && val > best ? val : best;
  }, 0);
  const totalRain = Number(alertData.rainfall_mm) || 0;
  const prob = Number(alertData.rain_probability_pct) || 0;

  if (alertData.alert_level === "none" && totalRain === 0) {
    return {
      label: "No Rain Expected",
      iconClass: "bi bi-sun-fill fs-2 text-success flex-shrink-0",
    };
  }
  if (maxSlotRain >= 7.5 || totalRain >= 15) {
    return {
      label: "Heavy Rain Expected",
      iconClass: "bi bi-cloud-rain-heavy-fill fs-2 text-primary flex-shrink-0",
    };
  }
  if (maxSlotRain >= 2.5 || totalRain >= 4 || prob >= 40) {
    return {
      label: "Moderate Rain Expected",
      iconClass: "bi bi-cloud-rain-fill fs-2 text-primary flex-shrink-0",
    };
  }
  return {
    label: "Light Rain Expected",
    iconClass: "bi bi-cloud-drizzle-fill fs-2 text-primary flex-shrink-0",
  };
}

function setupRainAlertPage(form) {
  const cityInput = document.getElementById("rainAlertCityInput");
  const suggestionsBox = document.getElementById("rainAlertSuggestions");
  const loadingBox = document.getElementById("rainAlertLoading");
  const errorBox = document.getElementById("rainAlertError");
  const noticeBox = document.getElementById("rainAlertNotice");
  const introBox = document.getElementById("rainAlertIntro");
  const dashboard = document.getElementById("rainAlertDashboard");

  async function fetchRainAlert(city) {
    const trimmed = (city || "").trim();
    if (!trimmed) {
      errorBox.textContent = "Please enter an Indian city, town, or PIN code.";
      showElement(errorBox);
      return;
    }

    if (suggestionsBox) hideElement(suggestionsBox);
    hideElement(errorBox);
    hideElement(noticeBox);
    hideElement(dashboard);
    hideElement(introBox);
    showElement(loadingBox);
    setActiveCityButton(trimmed);

    try {
      const response = await fetch(`/api/rain-alert?${buildLocationQuery(trimmed, cityInput)}`);
      const data = await response.json();

      if (!response.ok || data.status !== "ok") {
        throw new Error(data.error || "Unable to fetch rain alert data.");
      }

      if (data.weather && data.weather.api_notice && noticeBox) {
        noticeBox.textContent = data.weather.api_notice;
        showElement(noticeBox);
      }

      renderRainAlertDashboard(data.weather, data.rain_alert, data.ml_prediction, data.imd);
      showElement(dashboard);
    } catch (err) {
      errorBox.textContent = err.message || "An unexpected error occurred.";
      showElement(errorBox);
    } finally {
      hideElement(loadingBox);
    }
  }

  attachLocationAutocomplete(cityInput, suggestionsBox, fetchRainAlert);

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    fetchRainAlert(cityInput.value);
  });

  document.querySelectorAll(".rc-city-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const city = btn.dataset.city;
      clearInputCoords(cityInput);
      cityInput.value = city;
      fetchRainAlert(city);
    });
  });

  const initialCity = form.dataset.initialCity;
  if (initialCity) {
    cityInput.value = initialCity;
    fetchRainAlert(initialCity);
  }
}

function renderRainAlertDashboard(weather, alertData, mlPrediction, imdInfo) {
  document.getElementById("alertCityTitle").textContent = `${alertData.city}, India`;
  document.getElementById("alertForecastPeriod").textContent = `Forecast Period: ${alertData.forecast_period}`;

  const displayStatus = classifyRainAlertDisplay(alertData);
  const statusHeadingEl = document.getElementById("alertStatusHeading");
  const statusIconEl = document.getElementById("alertStatusIcon");
  if (statusHeadingEl) statusHeadingEl.textContent = displayStatus.label;
  if (statusIconEl) statusIconEl.className = displayStatus.iconClass;

  const badgeEl = document.getElementById("alertStatusBadge");
  badgeEl.textContent = alertData.alert_status;
  const badgeClasses = {
    high: "badge fs-6 px-3 py-2 bg-primary text-white",
    moderate: "badge fs-6 px-3 py-2 bg-info text-dark",
    low: "badge fs-6 px-3 py-2 bg-light text-dark border",
    none: "badge fs-6 px-3 py-2 bg-success text-white",
    unavailable: "badge fs-6 px-3 py-2 bg-secondary text-white",
  };
  badgeEl.className = badgeClasses[alertData.alert_level] || badgeClasses.unavailable;

  document.getElementById("alertMessageText").textContent = alertData.alert_message;
  document.getElementById("alertRainfallNote").textContent = alertData.rainfall_note;

  // Alert Metrics Cards
  const condEl = document.getElementById("alertCondition");
  if (condEl) condEl.textContent = weather.description || "Unavailable";

  document.getElementById("alertRainProb").textContent =
    alertData.rain_probability_pct !== null && alertData.rain_probability_pct !== undefined
      ? `${alertData.rain_probability_pct}%`
      : "Unavailable";

  const rainfallEl = document.getElementById("alertRainfallMm");
  if (alertData.rainfall_available && alertData.rainfall_mm !== null) {
    rainfallEl.textContent = `${alertData.rainfall_mm} mm`;
  } else {
    rainfallEl.textContent = "Unavailable";
  }

  document.getElementById("alertTemp").textContent =
    weather.temperature !== null ? `${weather.temperature} °C` : "N/A";

  const hwEl = document.getElementById("alertHumidityWind");
  if (hwEl) {
    const hum = weather.humidity !== null ? `${weather.humidity}%` : "N/A";
    const wind = weather.wind_speed !== null ? `${weather.wind_speed} km/h` : "N/A";
    hwEl.textContent = `${hum} / ${wind}`;
  }

  // Forecast-Based Alert Windows
  document.getElementById("alertForecastSource").textContent =
    alertData.forecast_source ? `Source: ${alertData.forecast_source}` : "";

  const slotsGrid = document.getElementById("alertSlotsGrid");
  slotsGrid.innerHTML = "";
  const slots = alertData.upcoming_slots || [];
  if (slots.length === 0) {
    slotsGrid.innerHTML =
      '<div class="col-12"><p class="text-muted mb-0">Rainfall information is currently unavailable.</p></div>';
  } else {
    slots.forEach((slot) => {
      const pop = slot.rain_probability_pct !== null ? `${slot.rain_probability_pct}%` : "Unavailable";
      const rainMm =
        slot.rain_3h_mm !== null && slot.rain_3h_mm !== undefined
          ? `${slot.rain_3h_mm} mm`
          : "Unavailable";
      const col = document.createElement("div");
      col.className = "col-sm-6 col-lg-3";
      col.innerHTML = `
        <div class="rc-day-card">
          <div class="fw-semibold text-dark">${escapeHtml(slot.date_label)}</div>
          <div class="small text-muted mb-2">${escapeHtml(slot.time_label)} IST</div>
          <div class="small fw-medium text-secondary mb-2">${escapeHtml(slot.description)}</div>
          <div class="small d-flex justify-content-between">
            <span class="text-muted">Rain Chance:</span>
            <span class="fw-semibold">${escapeHtml(pop)}</span>
          </div>
          <div class="small d-flex justify-content-between">
            <span class="text-muted">Rainfall:</span>
            <span class="fw-semibold">${escapeHtml(rainMm)}</span>
          </div>
          <div class="small d-flex justify-content-between">
            <span class="text-muted">Temp:</span>
            <span class="fw-semibold">${escapeHtml(slot.temperature ?? "N/A")} °C</span>
          </div>
        </div>
      `;
      slotsGrid.appendChild(col);
    });
  }

  // Separate Current-Conditions ML Reference
  const mlBadge = document.getElementById("alertMlBadge");
  mlBadge.textContent = `${mlPrediction.prediction} (${mlPrediction.probability}%)`;
  mlBadge.className = mlPrediction.is_rain_likely ? "rc-badge-rain" : "rc-badge-clear";
  document.getElementById("alertMlSummary").textContent = mlPrediction.explanation;

  renderImdInformation(imdInfo, weather.coordinates);
}

function renderImdInformation(imdInfo, coordinates) {
  const section = document.getElementById("imdInfoSection");
  if (!section) return;

  const notice = document.getElementById("imdNotice");
  const alertsContainer = document.getElementById("imdAlerts");
  const radarContainer = document.getElementById("imdRadar");
  const radarCaption = document.getElementById("imdRadarCaption");
  const radarMapSection = document.getElementById("imdRadarMapSection");
  const radarImage = document.getElementById("imdRadarImage");
  const radarLink = document.getElementById("imdRadarLink");
  const info = imdInfo || {};

  const alerts = info.alerts || [];
  const imageUrl = info.radar && info.radar.image_url;
  const tileUrl = info.radar && info.radar.tile_url;
  const noticeText = info.notice || "";

  // Never show developer env setup notices to end users if no alerts or radar are present
  if (!alerts.length && !imageUrl && !tileUrl && (!noticeText || noticeText.includes("IMD_DISTRICT_ID_MAP"))) {
    hideElement(section);
    return;
  }

  notice.textContent = noticeText || "Official district bulletin status unavailable.";
  alertsContainer.innerHTML = "";
  alerts.forEach((alert) => {
    const color = (alert.severity_color || "").toLowerCase();
    let alertClass = "alert alert-warning mb-0";
    if (color === "red") alertClass = "alert alert-danger mb-0";
    else if (color === "green") alertClass = "alert alert-info mb-0";

    const card = document.createElement("div");
    card.className = alertClass;
    const title = document.createElement("strong");
    title.textContent = alert.title || "Official district warning";
    const description = document.createElement("p");
    description.className = "small mb-0 mt-1";
    description.textContent = alert.description || "";
    card.append(title, description);
    if (alert.valid_from || alert.valid_until || alert.source) {
      const meta = document.createElement("p");
      meta.className = "small mb-0 mt-1 opacity-75";
      const timeRange = [alert.valid_from, alert.valid_until].filter(Boolean).join(" to ");
      meta.textContent = [alert.source, timeRange].filter(Boolean).join(" • ");
      card.appendChild(meta);
    }
    alertsContainer.appendChild(card);
  });

  if (imageUrl) {
    if (radarCaption) {
      const stName = info.radar.station_name || "Nearest IMD Station";
      const distText =
        info.radar.distance_km !== null && info.radar.distance_km !== undefined
          ? ` (~${info.radar.distance_km} km away)`
          : "";
      radarCaption.textContent = `Nearest Active IMD Doppler Radar: ${stName}${distText}`;
    }
    radarImage.src = imageUrl;
    radarLink.href = imageUrl;
    radarImage.onerror = () => hideElement(radarContainer);
    showElement(radarContainer);
  } else {
    radarImage.onerror = null;
    radarImage.removeAttribute("src");
    hideElement(radarContainer);
  }

  const latitude = coordinates && Number(coordinates.lat);
  const longitude = coordinates && Number(coordinates.lon);
  if (tileUrl && Number.isFinite(latitude) && Number.isFinite(longitude) && window.L) {
    let map = radarMapSection._raincastMap;
    if (!map) {
      map = window.L.map("imdRadarMap").setView([latitude, longitude], 7);
      window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 18,
        attribution: "&copy; OpenStreetMap contributors",
      }).addTo(map);
      radarMapSection._raincastMap = map;
    } else {
      map.setView([latitude, longitude], 7);
    }

    if (radarMapSection._raincastRadarLayer) {
      map.removeLayer(radarMapSection._raincastRadarLayer);
    }
    radarMapSection._raincastRadarLayer = window.L.tileLayer(tileUrl, {
      opacity: 0.65,
      attribution: "India Meteorological Department",
      maxZoom: 12,
    }).addTo(map);
    showElement(radarMapSection);
    window.setTimeout(() => map.invalidateSize(), 0);
  } else {
    hideElement(radarMapSection);
  }
  showElement(section);
}
