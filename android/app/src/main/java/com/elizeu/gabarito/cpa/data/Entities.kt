package com.elizeu.gabarito.cpa.data

import androidx.room.Entity
import androidx.room.Index
import androidx.room.PrimaryKey

/** Tabelas locais (Room/SQLite) — mesmo contrato do `cpa_gabarito.db` do servidor. */

@Entity(tableName = "classes")
data class ClassEntity(
    @PrimaryKey val id: Long,
    val segment: String,
    val name: String
)

@Entity(tableName = "students", indices = [Index("classId")])
data class StudentEntity(
    @PrimaryKey val id: Long,
    val studentCode: String,
    val fullName: String,
    val classId: Long
)

@Entity(tableName = "exams", indices = [Index("classId")])
data class ExamEntity(
    @PrimaryKey val id: Long,
    val title: String,
    val classId: Long,
    val className: String,
    val questionCount: Int,
    val totalPoints: String
)

@Entity(tableName = "exam_questions", primaryKeys = ["examId", "questionNumber"])
data class ExamQuestionEntity(
    val examId: Long,
    val questionNumber: Int,
    val correctOption: String,
    val points: String
)

@Entity(tableName = "graded_exams", primaryKeys = ["examId", "studentId"])
data class GradedExamEntity(
    val examId: Long,
    val studentId: Long,
    val answersJson: String,
    val correctCount: Int,
    val wrongCount: Int,
    val blankCount: Int,
    val finalScore: String,
    val gradedAt: String,
    /** false = corrigida no celular e ainda não enviada ao computador. */
    val synced: Boolean
)

/** Linha da tela Provas Corrigidas (aluno + nota, se houver). */
data class StudentScore(
    val studentId: Long,
    val fullName: String,
    val studentCode: String,
    val finalScore: String?,
    val correctCount: Int?,
    val wrongCount: Int?,
    val gradedAt: String?,
    val synced: Boolean?
)

data class ExamSummary(
    val id: Long,
    val title: String,
    val className: String,
    val questionCount: Int,
    val totalPoints: String,
    val gradedCount: Int,
    val pendingCount: Int
)
