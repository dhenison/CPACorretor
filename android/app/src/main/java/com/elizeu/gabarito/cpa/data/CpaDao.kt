package com.elizeu.gabarito.cpa.data

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Transaction

@Dao
interface CpaDao {
    @Query(
        """SELECT e.id, e.title, e.className, e.questionCount, e.totalPoints,
           (SELECT COUNT(*) FROM graded_exams g WHERE g.examId = e.id) AS gradedCount,
           (SELECT COUNT(*) FROM graded_exams g WHERE g.examId = e.id AND g.synced = 0) AS pendingCount
           FROM exams e ORDER BY e.id DESC"""
    )
    suspend fun examSummaries(): List<ExamSummary>

    @Query("SELECT * FROM exams WHERE id = :id")
    suspend fun exam(id: Long): ExamEntity?

    @Query("SELECT * FROM exam_questions WHERE examId = :examId ORDER BY questionNumber")
    suspend fun questions(examId: Long): List<ExamQuestionEntity>

    @Query("SELECT * FROM students WHERE id = :id")
    suspend fun student(id: Long): StudentEntity?

    @Query("SELECT * FROM students WHERE classId = :classId ORDER BY fullName COLLATE NOCASE")
    suspend fun studentsOfClass(classId: Long): List<StudentEntity>

    @Query(
        """SELECT s.id AS studentId, s.fullName, s.studentCode, g.finalScore, g.correctCount,
           g.wrongCount, g.gradedAt, g.synced
           FROM students s LEFT JOIN graded_exams g ON g.studentId = s.id AND g.examId = :examId
           WHERE s.classId = (SELECT classId FROM exams WHERE id = :examId)
           ORDER BY s.fullName COLLATE NOCASE"""
    )
    suspend fun scores(examId: Long): List<StudentScore>

    @Query("SELECT * FROM graded_exams WHERE examId = :examId AND studentId = :studentId")
    suspend fun graded(examId: Long, studentId: Long): GradedExamEntity?

    @Query("SELECT * FROM graded_exams WHERE synced = 0")
    suspend fun pending(): List<GradedExamEntity>

    @Query("SELECT * FROM graded_exams")
    suspend fun allGraded(): List<GradedExamEntity>

    @Query("UPDATE graded_exams SET synced = 1 WHERE examId = :examId AND studentId = :studentId")
    suspend fun markSynced(examId: Long, studentId: Long)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertGraded(item: GradedExamEntity)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertClasses(items: List<ClassEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertStudents(items: List<StudentEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertExams(items: List<ExamEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertQuestions(items: List<ExamQuestionEntity>)

    @Query("DELETE FROM classes") suspend fun clearClasses()
    @Query("DELETE FROM students") suspend fun clearStudents()
    @Query("DELETE FROM exams") suspend fun clearExams()
    @Query("DELETE FROM exam_questions") suspend fun clearQuestions()

    /** Remove notas sincronizadas de provas/alunos que não existem mais no servidor. */
    @Query(
        """DELETE FROM graded_exams WHERE synced = 1 AND
           (examId NOT IN (SELECT id FROM exams) OR studentId NOT IN (SELECT id FROM students))"""
    )
    suspend fun pruneOrphans()

    /** Substitui o catálogo (turmas, alunos, provas) preservando notas pendentes. */
    @Transaction
    suspend fun replaceCatalog(
        classes: List<ClassEntity>,
        students: List<StudentEntity>,
        exams: List<ExamEntity>,
        questions: List<ExamQuestionEntity>
    ) {
        clearQuestions(); clearExams(); clearStudents(); clearClasses()
        insertClasses(classes); insertStudents(students); insertExams(exams); insertQuestions(questions)
        pruneOrphans()
    }
}
