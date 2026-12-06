package id.local.kuramadl.engine

import android.net.Uri
import org.json.JSONArray
import org.json.JSONObject

/** Bentuk data yang dikirim engine.api ke layar Compose. */

data class SearchItem(
    val title: String,
    val url: String,
    val meta: String,
    val type: String,
    val status: String,
)

data class EpisodeEntry(
    val number: Int,
    val url: String,
)

data class AnimeInfo(
    val animeId: String,
    val title: String,
    val url: String,
    val cover: String,
    val episodes: List<EpisodeEntry>,
)

data class MirrorLink(
    val label: String,
    val quality: String,
    val url: String,
    val info: String,
)

data class SubscriptionEntry(
    val key: String,
    val animeId: String,
    val title: String,
    val url: String,
    val lastEpisode: Int,
    val latestEpisode: Int,
    val quality: String,
    val source: String,
    val mode: String,
    val maxEpisodes: Int,
    val addedAt: String,
    val lastChecked: String,
)

data class HistoryEntry(
    val key: String,
    val url: String,
    val title: String,
    val quality: String,
    val source: String,
    val folder: String,
    val time: String,
)

data class FailedEntry(
    val key: String,
    val url: String,
    val title: String,
    val episode: Int,
    val folder: String,
    val quality: String,
    val source: String,
    val reason: String,
    val kind: String,
    val attempts: Int,
    val time: String,
)

data class EngineOptions(
    val qualities: List<String>,
    val sources: List<String>,
    val defaultQuality: String,
    val defaultSource: String,
    val defaultMode: String,
    val defaultMaxEpisodes: Int,
    val threads: Int,
    val parallel: Boolean,
)

data class SubscriptionResult(
    val added: Boolean,
    val existing: Boolean,
    val item: SubscriptionEntry?,
)

data class SettingsData(
    val version: String,
    val qualities: List<String>,
    val sources: List<String>,
    val quality: String,
    val source: String,
    val parallel: Boolean,
    val threads: Int,
    val historyDays: Int,
    val siteUrl: String,
    val minFreeMb: Int,
    val speedLimitKb: Int,
    val partMaxAgeDays: Int,
    val verifyMedia: Boolean,
    val fileTemplate: String,
    val folderTemplate: String,
    val notifyEnabled: Boolean,
    val notifyDownloads: Boolean,
    val telegramTokenSet: Boolean,
    val telegramChat: String,
    val telegramControl: Boolean,
    val webhookSet: Boolean,
    val defaultSubMode: String,
    val defaultSubMaxEpisodes: Int,
    val retryMaxAttempts: Int,
    val retryBackoffMinutes: Int,
)

data class BackupResult(
    val path: String,
    val name: String,
    val size: Long,
    val includesSecrets: Boolean,
)

data class RestoreResult(
    val restored: Boolean,
    val settings: SettingsData?,
)

object EngineModels {

    fun parseSearch(json: String): Result<List<SearchItem>> = parse(json) { data ->
        val results = data.optJSONArray("results") ?: JSONArray()
        (0 until results.length()).map { index ->
            val item = results.getJSONObject(index)
            SearchItem(
                title = item.optString("title"),
                url = item.optString("url"),
                meta = item.optString("meta"),
                type = item.optString("type"),
                status = item.optString("status"),
            )
        }
    }

    fun parseAnimeInfo(json: String): Result<AnimeInfo> = parse(json) { data ->
        val episodes = data.optJSONArray("episodes") ?: JSONArray()
        AnimeInfo(
            animeId = data.optString("anime_id"),
            title = data.optString("title"),
            url = data.optString("url"),
            cover = data.optString("cover"),
            episodes = (0 until episodes.length()).map { index ->
                val item = episodes.getJSONObject(index)
                EpisodeEntry(
                    number = item.optInt("episode"),
                    url = item.optString("url"),
                )
            },
        )
    }

    fun parseEpisodeLinks(json: String): Result<List<MirrorLink>> = parseList(json) { item ->
        MirrorLink(
            label = item.optString("label").ifBlank { "Link" },
            quality = item.optString("quality"),
            url = item.optString("url"),
            info = item.optString("info"),
        )
    }

    fun parseSubscriptions(json: String): Result<List<SubscriptionEntry>> =
        parseItems(json) { item -> subscription(item) }

    fun parseSubscriptionResult(json: String): Result<SubscriptionResult> =
        parse(json) { data ->
            SubscriptionResult(
                added = data.optBoolean("added"),
                existing = data.optBoolean("existing"),
                item = data.optJSONObject("item")?.let { entry ->
                    subscription(entry)
                },
            )
        }

    fun parseRemoved(json: String): Result<Boolean> = parse(json) { data ->
        data.optBoolean("removed")
    }

    fun parseCleared(json: String): Result<Int> = parse(json) { data ->
        data.optInt("cleared")
    }

    fun parseHistory(json: String): Result<List<HistoryEntry>> = parseItems(json) { item ->
        HistoryEntry(
            key = item.optString("key"),
            url = item.optString("url"),
            title = item.optString("title"),
            quality = item.optString("quality"),
            source = item.optString("source"),
            folder = item.optString("folder"),
            time = item.optString("time"),
        )
    }

    fun parseFailed(json: String): Result<List<FailedEntry>> = parseItems(json) { item ->
        FailedEntry(
            key = item.optString("key"),
            url = item.optString("url"),
            title = item.optString("title"),
            episode = item.optInt("episode"),
            folder = item.optString("folder"),
            quality = item.optString("quality"),
            source = item.optString("source"),
            reason = item.optString("reason"),
            kind = item.optString("kind"),
            attempts = item.optInt("attempts", 1),
            time = item.optString("time"),
        )
    }

    fun parseOptions(json: String): Result<EngineOptions> = parse(json) { data ->
        EngineOptions(
            qualities = stringList(data.optJSONArray("qualities")),
            sources = stringList(data.optJSONArray("sources")),
            defaultQuality = data.optString("default_quality"),
            defaultSource = data.optString("default_source"),
            defaultMode = data.optString("default_mode").ifBlank { "auto" },
            defaultMaxEpisodes = data.optInt("default_max_episodes"),
            threads = data.optInt("threads", 8),
            parallel = data.optBoolean("parallel", true),
        )
    }

    fun parseSettings(json: String): Result<SettingsData> = parse(json) { data ->
        settings(data)
    }

    fun parseBackup(json: String): Result<BackupResult> = parse(json) { data ->
        BackupResult(
            path = data.optString("path"),
            name = data.optString("name"),
            size = data.optLong("size"),
            includesSecrets = data.optBoolean("includes_secrets"),
        )
    }

    fun parseRestore(json: String): Result<RestoreResult> = parse(json) { data ->
        RestoreResult(
            restored = data.optBoolean("restored"),
            settings = data.optJSONObject("settings")?.let { settings(it) },
        )
    }

    fun parseLogTail(json: String): Result<List<String>> = parse(json) { data ->
        stringList(data.optJSONArray("lines"))
    }

    fun parseText(json: String): Result<String> = parse(json) { data ->
        data.optString("text")
    }

    fun parseRetry(json: String): Result<Pair<Int, Int>> = parse(json) { data ->
        data.optInt("success") to data.optInt("failed")
    }

    /** Kunci riwayat mengikuti engine: path URL tanpa garis miring akhir. */
    fun historyKey(url: String): String {
        val path = runCatching { Uri.parse(url).path }.getOrNull().orEmpty()
        return path.trimEnd('/').lowercase()
    }

    private fun settings(item: JSONObject) = SettingsData(
        version = item.optString("version"),
        qualities = stringList(item.optJSONArray("qualities")),
        sources = stringList(item.optJSONArray("sources")),
        quality = item.optString("quality"),
        source = item.optString("source"),
        parallel = item.optBoolean("parallel", true),
        threads = item.optInt("threads", 8),
        historyDays = item.optInt("history_days"),
        siteUrl = item.optString("site_url"),
        minFreeMb = item.optInt("min_free_mb"),
        speedLimitKb = item.optInt("speed_limit_kb"),
        partMaxAgeDays = item.optInt("part_max_age_days"),
        verifyMedia = item.optBoolean("verify_media"),
        fileTemplate = item.optString("file_template"),
        folderTemplate = item.optString("folder_template").ifBlank { "{anime}" },
        notifyEnabled = item.optBoolean("notify_enabled"),
        notifyDownloads = item.optBoolean("notify_downloads", true),
        telegramTokenSet = item.optBoolean("telegram_token_set"),
        telegramChat = item.optString("telegram_chat"),
        telegramControl = item.optBoolean("telegram_control"),
        webhookSet = item.optBoolean("webhook_set"),
        defaultSubMode = item.optString("default_sub_mode").ifBlank { "auto" },
        defaultSubMaxEpisodes = item.optInt("default_sub_max_episodes"),
        retryMaxAttempts = item.optInt("retry_max_attempts"),
        retryBackoffMinutes = item.optInt("retry_backoff_minutes"),
    )

    private fun subscription(item: JSONObject) = SubscriptionEntry(
        key = item.optString("key"),
        animeId = item.optString("anime_id"),
        title = item.optString("title"),
        url = item.optString("url"),
        lastEpisode = item.optInt("last_episode"),
        latestEpisode = item.optInt("latest_episode"),
        quality = item.optString("quality"),
        source = item.optString("source"),
        mode = item.optString("mode").ifBlank { "auto" },
        maxEpisodes = item.optInt("max_episodes"),
        addedAt = item.optString("added_at"),
        lastChecked = item.optString("last_checked"),
    )

    private fun <T> parseItems(
        json: String,
        mapper: (JSONObject) -> T,
    ): Result<List<T>> = parse(json) { data ->
        val items = data.optJSONArray("items") ?: JSONArray()
        (0 until items.length()).map { index ->
            mapper(items.getJSONObject(index))
        }
    }

    private fun <T> parseList(
        json: String,
        mapper: (JSONObject) -> T,
    ): Result<List<T>> = runCatching {
        val data = envelope(json).getJSONArray("data")
        (0 until data.length()).map { index ->
            mapper(data.getJSONObject(index))
        }
    }

    private fun <T> parse(
        json: String,
        block: (JSONObject) -> T,
    ): Result<T> = runCatching {
        block(envelope(json).getJSONObject("data"))
    }

    private fun envelope(json: String): JSONObject {
        val root = JSONObject(json)
        if (!root.optBoolean("ok")) {
            throw IllegalStateException(
                root.optString("error").ifBlank { "Permintaan ke engine gagal." },
            )
        }
        return root
    }

    private fun stringList(array: JSONArray?): List<String> {
        if (array == null) return emptyList()
        return (0 until array.length()).map { index -> array.optString(index) }
    }
}
