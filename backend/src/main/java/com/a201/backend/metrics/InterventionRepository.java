package com.a201.backend.metrics;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;

public interface InterventionRepository extends JpaRepository<Intervention, Long> {

	List<Intervention> findByTaskIdOrderById(long taskId);

	List<Intervention> findByTaskIdInOrderById(Collection<Long> taskIds);

	Optional<Intervention> findByIdAndTaskId(long id, long taskId);

}
