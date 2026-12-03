package com.elizeu.gabarito.cpa.data

import android.content.Context
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase

@Database(
    entities = [ClassEntity::class, StudentEntity::class, ExamEntity::class,
        ExamQuestionEntity::class, GradedExamEntity::class],
    version = 1,
    exportSchema = false
)
abstract class CpaDatabase : RoomDatabase() {
    abstract fun dao(): CpaDao

    companion object {
        @Volatile private var instance: CpaDatabase? = null

        fun get(context: Context): CpaDatabase = instance ?: synchronized(this) {
            instance ?: Room.databaseBuilder(context.applicationContext, CpaDatabase::class.java, "cpa_gabarito_app.db")
                .build().also { instance = it }
        }
    }
}
