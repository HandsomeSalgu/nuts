package com.a201.backend.equipment;

import java.util.List;
import java.util.Optional;

import org.springframework.data.jpa.repository.EntityGraph;
import org.springframework.data.jpa.repository.JpaRepository;

interface EquipmentRepository extends JpaRepository<Equipment, String> {

	List<Equipment> findAllByOrderByIdAsc();

	/** 작업 부위까지 불러온다. 응답은 트랜잭션 밖에서 만든다 (open-in-view: false) */
	@EntityGraph(attributePaths = "targets")
	Optional<Equipment> findWithTargetsById(String id);

}
