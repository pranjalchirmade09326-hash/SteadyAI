package com.steadyai.app.health

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import com.steadyai.app.session.SessionManager
import com.steadyai.app.session.TokenStore
import com.steadyai.core.model.health.HealthConnectSummaryRequest
import com.steadyai.core.network.api.ApiService
import com.steadyai.core.network.client.ApiClient
import com.steadyai.core.network.model.ApiErrorType
import com.steadyai.core.network.model.ApiResult
import dagger.hilt.EntryPoint
import dagger.hilt.InstallIn
import dagger.hilt.android.EntryPointAccessors
import dagger.hilt.components.SingletonComponent
import java.time.Instant
import java.time.ZoneOffset

class HealthConnectSyncWorker(
    appContext: Context,
    workerParams: WorkerParameters
) : CoroutineWorker(appContext, workerParams) {

    @EntryPoint
    @InstallIn(SingletonComponent::class)
    interface WorkerEntryPoint {
        fun healthService(): HealthConnectSummaryService
        fun apiService(): ApiService
        fun apiClient(): ApiClient
        fun sessionManager(): SessionManager
        fun tokenStore(): TokenStore
    }

    override suspend fun doWork(): Result {
        val entryPoint = EntryPointAccessors.fromApplication(applicationContext, WorkerEntryPoint::class.java)
        val tokenStore = entryPoint.tokenStore()
        val sessionManager = entryPoint.sessionManager()
        val token = tokenStore.getTokenSync() ?: return Result.success()

        val hasPermissions = entryPoint.healthService().hasRequiredPermissions().getOrNull() == true
        if (!hasPermissions) {
            return Result.success()
        }

        val windowEnd = Instant.now()
        val windowStart = windowEnd.minusSeconds(24 * 60 * 60)

        val summary = entryPoint.healthService().fetchAggregatedMetrics(windowStart, windowEnd).getOrElse {
            return Result.retry()
        }

        entryPoint.healthService().storeAggregatedSummary(summary)

        val request = HealthConnectSummaryRequest(
            date = summary.windowEnd.atOffset(ZoneOffset.UTC).toLocalDate().toString(),
            steps = summary.totalSteps,
            activityMinutes = summary.activeMinutes,
            sourceApp = summary.source
        )

        return when (
            val result = entryPoint.apiClient().execute {
                entryPoint.apiService().submitHealthConnectSummary(
                    request = request,
                    authorization = "Bearer $token"
                )
            }
        ) {
            is ApiResult.Success -> Result.success()
            is ApiResult.Failure -> {
                val error = result.error
                when {
                    error.type == ApiErrorType.UNAUTHORIZED || error.httpCode == 401 -> {
                        tokenStore.clearTokenSync()
                        sessionManager.clearSession()
                        Result.success()
                    }
                    error.type == ApiErrorType.NETWORK ||
                        error.type == ApiErrorType.TIMEOUT ||
                        (error.httpCode != null && error.httpCode >= 500) -> Result.retry()
                    else -> Result.failure()
                }
            }
        }
    }
}
